"""Sign-in with the chosen browser, without Playwright.

The browser is launched as a normal process, with `--remote-debugging-port` and a profile of its own,
opened straight on the sign-in page. The cookies are read with `Storage.getCookies` over the
DevTools protocol. Tabs are never touched: Vivaldi doesn't let a program create them.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse
from app.core.models import Cancelled
from app.i18n import t as tr


class LoginError(Exception):
    """The sign-in couldn't be completed (the message can be shown to the user)."""


class CDP:
    """A minimal client for Chrome's debugging protocol (DevTools), with no dependencies.
    It is only needed to ask the browser for its cookies and to close it."""

    def __init__(self, ws_url: str, timeout: float = 15, sock: socket.socket | None = None):
        u = urlparse(ws_url)
        self.sock = sock or socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError(tr("err.browser_cut"))
            resp += chunk
        status = resp.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 101 " not in status:
            raise ConnectionError(tr("err.browser_refused", status=status))
        self.buf = resp.split(b"\r\n\r\n", 1)[1]
        self.msg_id = 0

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError(tr("err.browser_closed"))
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, data: bytes, opcode: int = 0x1) -> None:
        self.sock.sendall(encode_frame(data, opcode, mask=os.urandom(4)))

    def _recv_message(self) -> str:
        message = b""
        while True:
            b1, b2 = self._read(2)
            opcode, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise ConnectionError(tr("err.browser_closed"))
            if opcode == 0x9:                      # ping -> pong
                self._send_frame(payload, 0xA)
                continue
            if opcode in (0x0, 0x1, 0x2):
                message += payload
                if b1 & 0x80:
                    return message.decode("utf-8", errors="replace")

    def send(self, method: str, params: dict | None = None) -> dict:
        self.msg_id += 1
        self._send_frame(json.dumps({"id": self.msg_id, "method": method, "params": params or {}}).encode())
        while True:
            msg = json.loads(self._recv_message())
            if msg.get("id") == self.msg_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", msg["error"]))
                return msg.get("result", {})

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def encode_frame(data: bytes, opcode: int = 0x1, mask: bytes | None = None) -> bytes:
    """A WebSocket frame (FIN=1). Clients always mask (RFC 6455)."""
    n = len(data)
    mask_bit = 0x80 if mask else 0
    header = bytearray([0x80 | opcode])
    if n < 126:
        header.append(mask_bit | n)
    elif n < 65536:
        header += bytes([mask_bit | 126]) + struct.pack(">H", n)
    else:
        header += bytes([mask_bit | 127]) + struct.pack(">Q", n)
    if not mask:
        return bytes(header) + data
    return bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def browser_command(exe: Path, port: int, profile: Path, url: str) -> list[str]:
    """How the sign-in browser is launched: its own profile, and a debugging port only this PC can reach."""
    return [str(exe), f"--remote-debugging-port={port}", f"--user-data-dir={profile.resolve()}",
            "--no-first-run", "--no-default-browser-check", "--new-window", url]


def devtools_info(port: int) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost: no proxy
    with opener.open(f"http://127.0.0.1:{port}/json/version", timeout=2) as r:
        return json.loads(r.read().decode())


def profile_dir_for(profiles_dir: Path, browser_name: str) -> Path:
    """A separate profile per browser: Chrome and its derivatives don't allow automating the normal profile."""
    return profiles_dir / (re.sub(r"\W", "", browser_name.lower()) or "browser")


def cookies_for_domain(cookies: list[dict], domain: str) -> dict[str, str]:
    """{name: value} of the cookies of `domain` and its subdomains; the root domain's win."""
    own = [c for c in cookies if c.get("domain", "").lstrip(".").endswith(domain)]
    own.sort(key=lambda c: c.get("domain") != f".{domain}")
    jar: dict[str, str] = {}
    for c in own:
        jar.setdefault(c["name"], c["value"])
    return jar


def forget_previous_tabs(profile: Path) -> None:
    """Vivaldi reopens the tabs from last time: each sign-in added one (seen).
    Only the tab list is deleted; the cookies live in another folder and the session is kept."""
    shutil.rmtree(profile / "Default" / "Sessions", ignore_errors=True)


def has_web_page(cdp: CDP) -> bool:
    """Is any web page still open? (It only reads the list: it doesn't touch tabs, which Vivaldi forbids.)
    Vivaldi's interface and Edge's extensions show up too, but they aren't http(s)."""
    try:
        targets = cdp.send("Target.getTargets").get("targetInfos", [])
    except RuntimeError:          # the browser doesn't allow it: unknown, keep waiting as usual
        return True
    return any(t.get("type") == "page" and str(t.get("url", "")).startswith(("http://", "https://")) for t in targets)


def login_and_read_cookies(exe: Path, browser_name: str, profiles_dir: Path, login_url: str,
                           domain: str, wanted: set[str], timeout: float = 600,
                           on_status: Callable[[str], None] | None = None,
                           cancel: threading.Event | None = None) -> tuple[dict[str, str], str]:
    """Opens the browser on `login_url` and waits until one of the `wanted` cookies shows up in
    `domain`. Returns (that domain's cookies, user-agent). Closes the browser when done."""
    say = on_status or (lambda _msg: None)
    port = free_port()
    profile = profile_dir_for(profiles_dir, browser_name)
    profile.mkdir(parents=True, exist_ok=True)
    forget_previous_tabs(profile)
    try:
        proc = subprocess.Popen(browser_command(exe, port, profile, login_url))
    except OSError as e:
        raise LoginError(tr("err.browser_open_failed", name=browser_name, detail=e)) from e

    cdp, info, last_error = None, {}, None
    deadline = time.time() + 40
    while time.time() < deadline and cdp is None:
        try:
            info = devtools_info(port)
            cdp = CDP(info["webSocketDebuggerUrl"])
        except Exception as e:
            last_error = e
            time.sleep(0.5)
    if cdp is None:
        try:
            proc.kill()
        except OSError:
            pass
        raise LoginError(tr("err.browser_no_answer", name=browser_name, detail=last_error))

    say(tr("msg.browser_opened", name=browser_name))

    def jar() -> dict[str, str]:
        return cookies_for_domain(cdp.send("Storage.getCookies").get("cookies", []), domain)

    try:
        deadline = time.time() + timeout
        cookies = jar()
        seen_page, closed_checks = False, 0
        while not (wanted & cookies.keys()):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            if time.time() > deadline:
                raise LoginError(tr("err.login_timeout"))
            time.sleep(1.5)
            # Did the person close the window? Brave and Edge close completely (the connection drops), but
            # Vivaldi stays open with no page (seen): without this, the app would wait until the
            # time limit with Connect disabled. Twice in a row, in case it was just changing pages.
            if has_web_page(cdp):
                seen_page, closed_checks = True, 0
            elif seen_page:
                closed_checks += 1
                if closed_checks >= 2:
                    raise LoginError(tr("err.login_window_closed", browser=browser_name))
            cookies = jar()
        time.sleep(3)              # let the redirect finish
        cookies = jar()
        user_agent = cdp.send("Browser.getVersion").get("userAgent") or info.get("User-Agent", "")
    except (LoginError, Cancelled):
        raise
    except OSError as e:           # the connection dropped: Brave and Edge close completely when the window is closed
        raise LoginError(tr("err.login_window_closed", browser=browser_name)) from e
    except Exception as e:         # anything else
        raise LoginError(tr("err.login_interrupted", detail=e)) from e
    finally:
        try:
            cdp.send("Browser.close")   # a clean close: the profile keeps the session for next time
        except Exception:
            pass
        cdp.close()
        try:
            proc.wait(timeout=15)
        except Exception:
            proc.kill()
    return cookies, user_agent
