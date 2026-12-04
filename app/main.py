"""Starts the window. Usage: `py -m app` (or double-click "Abrir PlaylistTransfer.bat")."""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

from app.api import Api
from app.storage import paths

TITLE = "PlaylistTransfer"
WIDTH, HEIGHT = 1120, 780              # logical pixels: pywebview multiplies them by Windows' scale
MIN_WIDTH, MIN_HEIGHT = 860, 620
MARGIN = 40                            # room around the window, so its edges are visible


def work_area() -> tuple[int, int] | None:
    """The main screen without the taskbar, in logical pixels (the units the window size is given in)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        if not user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):     # SPI_GETWORKAREA
            return None
        dpi = user32.GetDpiForSystem() if hasattr(user32, "GetDpiForSystem") else 96
    except (AttributeError, OSError):    # not Windows
        return None
    scale = (dpi or 96) / 96
    return round((rect.right - rect.left) / scale), round((rect.bottom - rect.top) / scale)


def window_size(work_width: int, work_height: int) -> tuple[int, int]:
    """The usual size, made smaller if the screen is: at 150% on a 1080p laptop (1280×688 logical) a 780-tall
    window had its bottom, with the main buttons, off screen. Never below the minimum."""
    return (max(MIN_WIDTH, min(WIDTH, work_width - MARGIN)), max(MIN_HEIGHT, min(HEIGHT, work_height - MARGIN)))


def ui_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))   # PyInstaller (F4)
    return base / "app" / "ui"


def own_taskbar_icon() -> None:
    """Windows groups the window with the process that opened it: with `py -m app`, the taskbar showed
    Python's icon. With an id of its own, the app shows up as itself (with its icon)."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PlaylistTransfer.App")
    except (AttributeError, OSError):    # not Windows
        pass


class HidingFormatter(logging.Formatter):
    """Nothing that opens an account reaches app.log, which is what someone attaches to an issue. tidalapi
    logs every failed request at INFO with its URL, and the URL carries the session id; errors can carry
    tokens or cookies. Applied to the whole line, tracebacks included, whoever wrote it."""
    import re as _re
    HIDE = [
        _re.compile(r"(?i)([?&](?:sessionId|access_token|refresh_token|token|code|code_verifier|client_secret)=)[^&\s'\"]+"),
        _re.compile(r"(?i)(\bBearer\s+)[^\s'\",}]+"),
        _re.compile(r"(?i)(\bSAPISIDHASH\s+)[^\s'\",}]+"),
        _re.compile(r"(?i)([\"']?(?:access_token|refresh_token|id_token|cookie|authorization|code_verifier)[\"']?\s*[:=]\s*[\"']?)"
                    r"(?!Bearer\b|SAPISIDHASH\b)[^\s'\",}&]+"),
        _re.compile(r"(\b(?:__Secure-[0-9A-Za-z]+|__Host-[0-9A-Za-z]+|SAPISID|APISID|HSID|SSID|SID|LOGIN_INFO)=)[^;\s'\"]+"),
    ]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for pattern in self.HIDE:
            text = pattern.sub(r"\1<hidden>", text)
        return text


def setup_logging() -> Path:
    """app.log in the data folder, with a cap: up to 1 MB and one previous copy (app.log.1). Sessions,
    tokens and cookies are hidden (HidingFormatter)."""
    from logging.handlers import RotatingFileHandler
    log_file = paths.data_dir() / "app.log"
    handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(HidingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return log_file


def show_message(text: str, flags: int = 0x40) -> None:
    """A Windows message box (0x40: information icon; 0x10: error). Without Windows, it's printed."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)
    except (AttributeError, OSError):    # not Windows
        print(text, file=sys.stderr)


# One copy per data folder. A second one couldn't load its page (pywebview serves it on a fixed port, taken by
# the first: a blank window, 2026-11-30), and two copies would write the same sessions, history and saved
# searches. The tests and real_check use their own folder, so they never take the user's open app as theirs.
_instance_locks: list = []
ERROR_ALREADY_EXISTS = 183
ALREADY_OPEN_CODE = 3                  # exit code of the automated test when another copy is open: it opened nothing


def already_open() -> bool:
    """True if another copy of the app is running with this data folder (it keeps a named mutex while open)."""
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (AttributeError, OSError):    # not Windows
        return False
    import hashlib
    folder = hashlib.sha1(str(paths.data_dir()).lower().encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    handle = kernel32.CreateMutexW(None, False, f"Local\\PlaylistTransfer-{folder}")
    if not handle:
        return False                     # can't tell: better to open than to refuse
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(wintypes.HANDLE(handle))
        return True
    _instance_locks.append(handle)       # held until the process ends
    return False


def release_instance() -> None:
    """For the tests: let go of the mutex (the app itself keeps it until it closes)."""
    import ctypes
    from ctypes import wintypes
    while _instance_locks:
        ctypes.WinDLL("kernel32").CloseHandle(wintypes.HANDLE(_instance_locks.pop()))


def _program_of(pid: int) -> str:
    """The path of the program a process runs, in lowercase. Empty if it can't be read."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    process = kernel32.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return ""
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        return path.value.lower() if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(process)


def find_window(title: str, exe: str | None = None) -> int | None:
    """The window with that exact title that belongs to this same program (or to `exe`). A folder called
    PlaylistTransfer can have the same title: it isn't the app."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    program = os.path.normcase(exe).lower() if exe else _program_of(os.getpid())
    found: list[int] = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))

    def look(hwnd, _):
        text = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, text, 256)
        if text.value != title:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if program and _program_of(pid.value) == program:
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(callback(look), 0)
    return found[0] if found else None


def bring_to_front() -> bool:
    """Shows the window that is already open (restored if minimized). False if it can't be found."""
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = find_window(TITLE)
        user32 = ctypes.WinDLL("user32")
    except (AttributeError, OSError):    # not Windows
        return False
    if not hwnd:
        return False
    handle = wintypes.HWND(hwnd)
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)     # SW_RESTORE
    user32.SetForegroundWindow(handle)
    return True


def show_startup_error(e: BaseException) -> None:
    """If the app can't open the window, the .exe (which has no console) would close without a word:
    the error is logged and a Windows message box says where the details are."""
    from app.i18n import t as tr
    logging.getLogger(__name__).exception("The app couldn't open")
    msg = tr("err.startup_failed", detail=f"{type(e).__name__}: {e}", log=paths.data_dir() / "app.log")
    if os.environ.get("PT_SMOKE") == "1":      # in the automated test nobody will click "OK"
        print(msg, file=sys.stderr, flush=True)
        return
    show_message(msg, 0x10)


# What the app only imports when connecting or going online: the startup test imports it on purpose,
# so a module missing from the package is caught when building it, not when someone clicks Connect
LOADED_LATER = ("tidalapi", "ytmusicapi", "requests", "ssl", "sqlite3")


# What the window (WebView2) keeps from the pages it loads. pywebview serves the UI with a local server
# (always http://127.0.0.1:42001) without saying not to cache: the window used old copies of some
# files and new ones of others. It happened after an update (2026-11-24): an index.html from 11/8 with the new
# JavaScript, and Remove duplicates didn't show its steps and hung while checking.
PAGE_CACHES = ("Cache", "Code Cache")


def forget_page_cache(webview_dir: Path) -> None:
    """Before opening the window: make sure it always loads this version's files. These are only copies of the
    app's UI (there are no sessions there: sign-in happens in the person's browser)."""
    import shutil
    for name in PAGE_CACHES:
        shutil.rmtree(Path(webview_dir) / "EBWebView" / "Default" / name, ignore_errors=True)


def missing_modules() -> list[str]:
    import importlib
    missing = []
    for name in LOADED_LATER:
        try:
            importlib.import_module(name)
        except Exception:
            logging.getLogger(__name__).exception("%s is missing from the package", name)
            missing.append(name)
    return missing


def end_smoke(ok: bool, missing: list[str]) -> None:
    """The automated startup test is over: the result comes out as the exit code (the .exe has no console).
    It ends the process right here: closing the window from this thread raced, now and then, with the window's
    own thread (.NET's InvalidAsynchronousStateException, and the process crashed after "UI ready" on CI)."""
    print("UI ready" if ok else "The UI never said it was ready", flush=True)
    logging.getLogger(__name__).info("Startup test: %s", "UI ready" if ok else "the UI didn't load")
    logging.shutdown()
    os._exit(0 if ok and not missing else 1)


def main() -> None:
    setup_logging()
    if already_open():
        if os.environ.get("PT_SMOKE") == "1":      # it opened nothing: not a pass, and nobody's windows are moved
            logging.getLogger(__name__).info("Startup test: the app was already open, nothing was tested")
            print("Already open", flush=True)
            sys.exit(ALREADY_OPEN_CODE)
        found = bring_to_front()
        logging.getLogger(__name__).info("The app was already open: %s", "brought it to the front" if found
                                         else "its window wasn't found, said so")
        if not found:
            from app.i18n import t as tr
            show_message(tr("err.already_open"))
        return
    try:
        run()
    except Exception as e:
        show_startup_error(e)
        sys.exit(1)


def _origin(uri: str) -> str:
    from urllib.parse import urlsplit
    parts = urlsplit(uri)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def guard_navigation(window) -> None:
    """The window never leaves the app. pywebview hands the API to whatever page the window shows and never
    checks where a call comes from (read in its code, 2026-12-04): a link or an .html file dropped on the
    window could remove songs or erase everything. Every navigation away from the app's own address
    (pywebview's local server) is cancelled; without that address, every one is. The address is fixed when the
    window opens: pywebview changes `real_url` to whatever the window is told to load."""
    log = logging.getLogger(__name__)
    app_origin = {"value": None}

    def on_navigation(_sender, args) -> None:
        uri = str(args.Uri)
        if uri == "about:blank" or (app_origin["value"] and _origin(uri) == app_origin["value"]):
            return
        args.Cancel = True
        log.warning("Blocked the window from leaving the app (%s)", _origin(uri) if "://" in uri else uri.split(":")[0])

    def attach(*_) -> None:
        app_origin["value"] = _origin(window.real_url) if window.real_url else None
        native = getattr(getattr(window, "native", None), "webview", None)
        if native is None:
            log.warning("Couldn't reach the window's browser to keep it inside the app")
            return
        native.NavigationStarting += on_navigation

    window.events.shown += attach


def run() -> None:
    import webview

    own_taskbar_icon()
    api = Api._create()
    from app import i18n
    logging.getLogger(__name__).info("PlaylistTransfer starting; language: %s", i18n.get_language())
    area = work_area()
    width, height = window_size(*area) if area else (WIDTH, HEIGHT)
    window = webview.create_window(TITLE, url=str(ui_dir() / "index.html"), js_api=api, width=width, height=height,
                                   min_size=(MIN_WIDTH, MIN_HEIGHT), background_color="#F3F1FA")
    guard_navigation(window)
    # The UI has no links; one asking for a new window would be handed to Windows (any address or program):
    # it goes to the same window instead, where guard_navigation stops it
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False

    def save_dialog(default_name: str):
        documents = Path.home() / "Documents"
        return window.create_file_dialog(webview.FileDialog.SAVE, save_filename=default_name,
                                         directory=str(documents if documents.is_dir() else Path.home()),
                                         file_types=(i18n.t("file.txt_type"),))

    api._save_dialog = save_dialog

    smoke = os.environ.get("PT_SMOKE") == "1"   # automated test: opens, waits for the UI and closes
    ready = threading.Event()
    api._on_ready = ready.set                    # the UI calls api.ui_ready() when it finishes loading

    def on_start():
        if smoke:
            missing = missing_modules()
            end_smoke(ready.wait(30), missing)

    forget_page_cache(paths.data_dir() / "webview")
    webview.start(on_start, debug=os.environ.get("PT_DEBUG") == "1", private_mode=False,
                  storage_path=str(paths.data_dir() / "webview"), icon=str(ui_dir() / "icon.ico"))
    if getattr(api, "_wiped", False):          # Settings › Erase everything: what was in use, now that it closed
        from app.storage.wipe import wipe
        logging.shutdown()
        wipe(paths.data_dir())


if __name__ == "__main__":
    main()
