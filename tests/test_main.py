"""Startup: if something fails before the window opens, the .exe (no console) says so instead of closing
silently, and the log has a cap."""
from __future__ import annotations

import ctypes
import logging
from types import SimpleNamespace as NS

import pytest

from app import main


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "PlaylistTransfer"


def test_a_startup_failure_is_shown_and_logged(data_dir, monkeypatch):
    shown = []
    monkeypatch.setattr(ctypes, "windll", NS(user32=NS(MessageBoxW=lambda h, text, title, flags: shown.append((text, title)))),
                        raising=False)

    def broken():
        raise RuntimeError("falta WebView2")
    monkeypatch.setattr(main, "run", broken)
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        with pytest.raises(SystemExit) as ex:
            main.main()
        assert ex.value.code == 1
        [(text, title)] = shown
        assert title == "PlaylistTransfer"
        assert "falta WebView2" in text and str(data_dir / "app.log") in text
        for h in root.handlers:
            h.flush()
        assert "falta WebView2" in (data_dir / "app.log").read_text(encoding="utf-8")
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)


def test_the_log_has_a_size_limit(data_dir):
    from logging.handlers import RotatingFileHandler
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        main.setup_logging()
        new = [h for h in root.handlers if h not in before]
        assert len(new) == 1 and isinstance(new[0], RotatingFileHandler)
        assert new[0].maxBytes == 1_000_000 and new[0].backupCount == 1
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)


SECRETS = ["3f2b6c1e-9a7d-4e21-b8c4-5d6e7f809a1b", "eyJhbGciOiJIUzI1NiJ9.payload.sig", "tok-REFRESH-1234567890",
           "1764850000_0a1b2c3d4e5f60718293a4b5c6d7e8f901234567", "AJi4QfH-sapisid-value", "g.a000-SID-cookie-value",
           "PKCE-verifier-abcdefghijklmnop", "auth-code-0987654321"]


def test_the_log_never_keeps_a_session(data_dir):
    """tidalapi logs every failed request, at INFO, with its URL, and the URL carries the session id; errors can
    carry tokens or cookies too. app.log is what someone attaches to an issue: none of it may reach the file
    (found reviewing tidalapi's code, 2026-12-04)."""
    import requests
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        log_file = main.setup_logging()
        log = logging.getLogger("tidalapi.request")
        url = f"https://api.tidal.com/v1/search?sessionId={SECRETS[0]}&countryCode=AR&limit=50"
        log.info("Request resulted in exception {}".format(requests.HTTPError(f"404 Client Error: Not Found for url: {url}")))
        log.warning("headers: {'authorization': 'Bearer %s'}", SECRETS[1])
        log.info('saved {"access_token": "%s", "refresh_token": "%s"}', SECRETS[1], SECRETS[2])
        log.info("authorization: SAPISIDHASH %s", SECRETS[3])
        log.info("cookie: __Secure-3PAPISID=%s; SAPISID=%s; SID=%s; PREF=f6=40000000", SECRETS[4], SECRETS[4], SECRETS[5])
        log.info("token request: grant_type=authorization_code&code=%s&code_verifier=%s", SECRETS[7], SECRETS[6])
        try:
            raise ValueError(f"failed for {url}")
        except ValueError:
            log.exception("with a traceback")
        for h in root.handlers:
            h.flush()
        text = log_file.read_text(encoding="utf-8")
        assert not [s for s in SECRETS if s in text]
        assert "api.tidal.com/v1/search" in text and "countryCode=AR" in text and "PREF=f6=40000000" in text
        assert text.count("<hidden>") >= len(SECRETS)
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)


def test_the_smoke_test_notices_a_module_missing_from_the_package(monkeypatch):
    """The window opens even without tidalapi: it would only fail on clicking Connect."""
    import importlib
    real = importlib.import_module

    def fake(name):
        if name == "tidalapi":
            raise ModuleNotFoundError(name)
        return real(name)
    monkeypatch.setattr(importlib, "import_module", fake)
    assert main.missing_modules() == ["tidalapi"]


def test_the_smoke_test_never_waits_for_a_click(data_dir, monkeypatch):
    """The error box would wait for a click forever: the automated test would hang without saying why."""
    shown = []
    monkeypatch.setattr(ctypes, "windll", NS(user32=NS(MessageBoxW=lambda *a: shown.append(a))), raising=False)
    monkeypatch.setenv("PT_SMOKE", "1")
    main.show_startup_error(RuntimeError("x"))
    assert shown == []


def test_the_window_never_reuses_old_copies_of_the_ui(tmp_path):
    """After an update, the window mixed an old index.html (from its cache) with the new JavaScript."""
    from app.main import forget_page_cache
    default = tmp_path / "EBWebView" / "Default"
    for name in ("Cache/Cache_Data", "Code Cache/js", "Local Storage"):
        (default / name).mkdir(parents=True)
        (default / name / "f").write_text("x")
    forget_page_cache(tmp_path)
    assert not (default / "Cache").exists() and not (default / "Code Cache").exists()
    assert (default / "Local Storage" / "f").exists()          # the rest of the window's data stays
    forget_page_cache(tmp_path / "no-existe")                   # the first time there's nothing: it doesn't fail


@pytest.mark.parametrize("ok, missing, code", [(True, [], 0), (False, [], 1), (True, ["tidalapi"], 1)])
def test_the_smoke_test_ends_with_its_result_without_closing_the_window(monkeypatch, ok, missing, code):
    """Closing the window from the test's thread crashed the .exe now and then on CI after "UI ready"."""
    ended = []
    monkeypatch.setattr(main.logging, "shutdown", lambda: None)
    monkeypatch.setattr(main.os, "_exit", lambda c: ended.append(c))
    main.end_smoke(ok, missing)
    assert ended == [code]


def test_a_second_copy_steps_aside(data_dir, monkeypatch):
    """A second copy couldn't load its page (pywebview's fixed port was taken: a blank window), and two
    copies would write the same sessions and history. Now the second one finds the first and steps aside."""
    import subprocess
    import sys
    main.release_instance()                                 # what other tests left held
    first = main.already_open()
    try:
        assert first is False                                   # nobody else had it open
        env = dict(__import__("os").environ, LOCALAPPDATA=str(data_dir.parent), PT_SMOKE="1")
        second = subprocess.run([sys.executable, "-m", "app"], env=env, capture_output=True, text=True,
                                timeout=60, cwd=str(main.Path(__file__).resolve().parent.parent))
        # The automated test tells it apart (it opened nothing) and never moves the person's windows
        assert second.returncode == main.ALREADY_OPEN_CODE != 0, second.stderr
        assert "Already open" in second.stdout
        assert "already open" in (data_dir / "app.log").read_text(encoding="utf-8")
    finally:
        main.release_instance()


def test_copies_with_different_data_folders_dont_see_each_other(tmp_path, monkeypatch):
    """The tests and real_check use their own folder: they must not take the user's open app as theirs."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "a"))
    try:
        assert main.already_open() is False
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "b"))
        assert main.already_open() is False
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "a"))
        assert main.already_open() is True
    finally:
        main.release_instance()


def test_if_the_open_window_cant_be_found_it_says_so(data_dir, monkeypatch):
    shown = []
    monkeypatch.setattr(main, "already_open", lambda: True)
    monkeypatch.setattr(main, "bring_to_front", lambda: False)
    monkeypatch.setattr(main, "show_message", lambda text: shown.append(text))
    monkeypatch.setattr(main, "run", lambda: pytest.fail("a second copy must not open a window"))
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        main.main()
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)
    assert shown and "PlaylistTransfer" in shown[0]


@pytest.mark.parametrize("work, size", [
    ((1920, 1032), (1120, 780)),      # 1080p at 100%: the usual size
    ((1280, 688), (1120, 648)),       # 1080p at 150% (many laptops): 780 tall didn't fit, the buttons below were off screen
    ((1080, 1872), (1040, 780)),      # a portrait screen: 1120 wide didn't fit
    ((800, 560), (860, 620)),         # smaller than the minimum: the minimum (Windows lets it be moved)
])
def test_the_window_opens_inside_the_screen(work, size):
    assert main.window_size(*work) == size


def test_the_window_is_created_with_the_size_that_fits(monkeypatch, data_dir):
    import sys
    created = {}

    class FakeWebview:
        class FileDialog:
            SAVE = 30

        settings = {"OPEN_EXTERNAL_LINKS_IN_BROWSER": True}

        def create_window(self, *a, **kw):
            created.update(kw)
            created["window"] = _fake_window()
            return created["window"]

        def start(self, *a, **kw):
            pass
    fake = FakeWebview()
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(main, "work_area", lambda: (1280, 688))
    main.run()
    assert (created["width"], created["height"]) == (1120, 648)
    assert created["min_size"] == (main.MIN_WIDTH, main.MIN_HEIGHT)
    # The window never leaves the app, and a link asking for a new window isn't handed to Windows
    assert created["window"].events.shown.items and fake.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] is False


class _Event:
    """Like pywebview's Event and a .NET event: handlers are added with +=."""

    def __init__(self):
        self.items = []

    def __iadd__(self, handler):
        self.items.append(handler)
        return self

    def fire(self, *args):
        for handler in self.items:
            handler(*args)


class _NavigationArgs:
    def __init__(self, uri):
        self.Uri, self.Cancel = uri, False


def _fake_window(real_url="http://127.0.0.1:42001/index.html"):
    from types import SimpleNamespace
    return SimpleNamespace(real_url=real_url, events=SimpleNamespace(shown=_Event()),
                           native=SimpleNamespace(webview=SimpleNamespace(NavigationStarting=_Event())))


@pytest.mark.parametrize("uri, allowed", [
    ("http://127.0.0.1:42001/index.html", True),
    ("http://127.0.0.1:42001/styles.css#top", True),
    ("HTTP://127.0.0.1:42001/", True),
    ("about:blank", True),
    ("https://example.com/", False),
    ("http://127.0.0.1:9999/page.html", False),        # another program on this PC
    ("http://localhost:42001/", False),
    ("file:///C:/Users/someone/Downloads/page.html", False),   # an .html file dropped on the window
    ("data:text/html,<script>alert(1)</script>", False),
    ("javascript:alert(1)", False),
])
def test_the_window_never_leaves_the_app(uri, allowed):
    """pywebview hands the API to whatever page the window shows and never checks where a call comes from
    (read in its code, 2026-12-04): a link or an .html file dropped on the window could remove songs or erase
    everything. Any navigation away from the app's own address is cancelled."""
    window = _fake_window()
    main.guard_navigation(window)
    window.events.shown.fire()
    args = _NavigationArgs(uri)
    window.native.webview.NavigationStarting.fire(None, args)
    assert args.Cancel is (not allowed)


def test_the_apps_address_is_fixed_when_the_window_opens():
    """pywebview changes `real_url` to whatever the window is told to load: following it let a page loaded by
    the browser itself (like a dropped file) allow itself. Found by tools/navigation_check.py on GitHub Actions."""
    window = _fake_window()
    main.guard_navigation(window)
    window.events.shown.fire()
    window.real_url = "file:///C:/Users/someone/Downloads/page.html"     # what pywebview's load_url does
    args = _NavigationArgs(window.real_url)
    window.native.webview.NavigationStarting.fire(None, args)
    assert args.Cancel is True
    own = _NavigationArgs("http://127.0.0.1:42001/index.html")
    window.native.webview.NavigationStarting.fire(None, own)
    assert own.Cancel is False


def test_without_the_apps_address_the_window_goes_nowhere():
    window = _fake_window(real_url=None)
    main.guard_navigation(window)
    window.events.shown.fire()
    args = _NavigationArgs("https://example.com/")
    window.native.webview.NavigationStarting.fire(None, args)
    assert args.Cancel is True


def test_the_work_area_is_read_from_windows():
    w, h = main.work_area()
    assert w >= 640 and h >= 480


def test_opening_it_again_brings_the_open_window_to_the_front(data_dir, monkeypatch):
    fronted = []
    monkeypatch.delenv("PT_SMOKE", raising=False)
    monkeypatch.setattr(main, "already_open", lambda: True)
    monkeypatch.setattr(main, "bring_to_front", lambda: fronted.append(1) or True)
    monkeypatch.setattr(main, "show_message", lambda text: pytest.fail("the window was found: nothing to say"))
    monkeypatch.setattr(main, "run", lambda: pytest.fail("a second copy must not open a window"))
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        main.main()
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)
    assert fronted == [1]


def test_another_programs_window_with_the_same_title_is_not_taken_as_the_app():
    """A folder called PlaylistTransfer can have that exact title: only a window of this same program counts.
    (The window here is never shown.)"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    title = "PlaylistTransfer test window"
    hwnd = user32.CreateWindowExW(0, "STATIC", title, 0, 0, 0, 10, 10, None, None, None, None)
    assert hwnd
    try:
        assert main.find_window(title) == hwnd
        assert main.find_window(title, exe="C:/Windows/explorer.exe") is None
    finally:
        user32.DestroyWindow(hwnd)
    assert main.find_window(title) is None
