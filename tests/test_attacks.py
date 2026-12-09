"""Trying to break into the app (2026-12-09): each test is one attempt, and the attempt must fail.

What someone could reach without already running code on your PC: a web page you visit (it can send
requests to 127.0.0.1), a link, and the files the app keeps. The attempts a browser can make are made
by a real one (headless Edge), with a negative control that proves the test would notice if they worked.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.auth import cdp_login
from app.connectors import registry
from tests.ui_helpers import make_api


# ---------------------------------------------------------------- links

TRICKY_LINKS = [
    "https://music.youtube.com.evil.example/", "https://music.youtube.com@evil.example/",
    "https://evil.example/https://music.youtube.com/", "http://music.youtube.com/", "HTTPS://evil.example/",
    "javascript:alert(1)", "file:///C:/Windows/System32/calc.exe", "C:\\Windows\\System32\\calc.exe",
    "https://music.youtube.com\\@evil.example/", "https://music.youtube.com:444/",
    # a link is handed to the browser on its command line: nothing that could pass for another argument
    "https://music.youtube.com/ --new-window file:///C:/", 'https://music.youtube.com/" --gpu-launcher=calc',
    "https://music.youtube.com/\n--flag", "https://music.youtube.com/\t--flag", "https://open.spotify.com/\x00",
    None, 42, ["https://music.youtube.com/"], {"url": "https://music.youtube.com/"},
]
GOOD_LINKS = ["https://music.youtube.com/playlist?list=PLx", "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
              "https://listen.tidal.com/playlist/0b5df380-47d3-48fe-ae66-8f0dba90b1ee", "https://developer.spotify.com/dashboard"]


def test_a_tricky_link_never_opens_anything_but_a_music_service(tmp_path):
    assert [u for u in TRICKY_LINKS if registry.is_allowed_link(u)] == []
    assert all(registry.is_allowed_link(u) for u in GOOD_LINKS)
    api, _, _ = make_api(tmp_path)
    for u in TRICKY_LINKS:
        assert "error" in api.open_url(u)
    assert api._open_url_calls == []


# ---------------------------------------------------------------- the window's local server

def _get(port: int, path: str, method: str = "GET", body: bytes | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body)       # the path is sent as it is: no client cleans it up
    r = conn.getresponse()
    return r.status, r.read()


@pytest.fixture(scope="module")
def ui_server(tmp_path_factory):
    """pywebview's own server, as the app starts it: serving the folder of the page it shows. Next to that
    folder there's a file that must never come out."""
    from webview.http import BottleServer
    root = tmp_path_factory.mktemp("served")
    (root / "ui").mkdir()
    (root / "ui" / "index.html").write_text("<p>app</p>", encoding="utf-8")
    (root / "secret.txt").write_text("SESSION-SECRET", encoding="utf-8")
    port = cdp_login.free_port()
    _, _, server = BottleServer.start_server([str(root / "ui" / "index.html")], port)
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            if _get(port, "/index.html")[0] == 200:
                break
        except OSError:
            time.sleep(0.1)
    return port, server


TRAVERSALS = ["/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/..%5csecret.txt", "/..\\secret.txt",
              "/%2e%2e%5csecret.txt", "/ui/../../secret.txt", "//../secret.txt", "/....//secret.txt"]


def test_a_web_page_cant_read_files_through_the_windows_server(ui_server):
    """Any web page can send requests to 127.0.0.1. The server only hands out the app's own page (public: the code
    is open), never a file outside its folder."""
    port, _ = ui_server
    assert _get(port, "/index.html") == (200, b"<p>app</p>")              # control: the server answers
    leaks = [p for p in TRAVERSALS if b"SESSION-SECRET" in _get(port, p)[1]]
    assert leaks == []


def test_the_servers_api_door_runs_nothing(ui_server):
    """pywebview's server has an HTTP door for the API (/js_api/<id>). In this version nothing is ever plugged into
    it: a request there, even with the right id, calls nothing."""
    port, server = ui_server
    call = json.dumps({"uid": "master", "func": "wipe_data", "params": [True], "id": "1"}).encode()
    status, body = _get(port, f"/js_api/{server.uid}", "POST", call)
    assert body in (b"", b"null") and server.js_callback == {}


def test_pywebview_never_plugs_anything_into_that_door():
    """The test above holds only while pywebview never fills `js_callback`. If an update starts doing it, this fails
    and the door has to be looked at again."""
    import webview
    root = Path(webview.__file__).parent
    fills = re.compile(r"js_callback\s*\[[^\]]*\]\s*=|js_callback\.(update|setdefault)\(|js_callback\s*=(?!\s*\{\}\s*$)")
    found = [f"{p.relative_to(root)}:{n}" for p in root.rglob("*.py")
             for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if fills.search(line)]
    assert found == []


# ---------------------------------------------------------------- the sign-in browser's debugging port

def test_the_sign_in_browser_never_lets_web_pages_into_its_debugging_port(tmp_path):
    cmd = cdp_login.browser_command(Path("browser.exe"), 51234, tmp_path, "https://accounts.google.com/")
    assert "--remote-debugging-port=51234" in cmd
    assert not any(a.startswith(("--remote-allow-origins", "--remote-debugging-address")) for a in cmd)


def _edge() -> Path:
    from app.auth.browsers import installed_browsers
    for b in installed_browsers():
        if b.exe.name.lower() == "msedge.exe" and b.exe.exists():
            return b.exe
    (pytest.fail if os.environ.get("CI") else pytest.skip)("Edge isn't installed")


def _launch(exe: Path, profile: Path, *extra: str) -> tuple[subprocess.Popen, int, dict]:
    port = cdp_login.free_port()
    proc = subprocess.Popen([*cdp_login.browser_command(exe, port, profile, "about:blank"), "--headless=new", *extra])
    deadline = time.time() + 30
    while True:
        try:
            return proc, port, cdp_login.devtools_info(port)
        except OSError:
            if time.time() > deadline:
                proc.kill()
                raise
            time.sleep(0.3)


ATTACK = """async ([ws, port]) => {
  const opened = await new Promise(done => {
    const s = new WebSocket(ws);
    s.onopen = () => { s.close(); done(true); };
    s.onerror = s.onclose = () => done(false);
    setTimeout(() => done(false), 5000);
  });
  let read = null;
  try { read = await (await fetch(`http://127.0.0.1:${port}/json/version`)).text(); } catch (e) {}
  return { opened, read };
}"""


def test_a_web_page_cant_take_over_the_sign_in_browser(browser, tmp_path):
    """While you sign in to YouTube Music, the browser has a debugging port open on your PC, and through it the app
    reads the cookies. A web page (any site you have open) tries to use it, even knowing its exact address: it
    can't connect and can't read it. The app's own client can (control), and a browser launched with
    `--remote-allow-origins=*` lets the page in (negative control: the test notices)."""
    exe = _edge()
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<p>some site</p>", encoding="utf-8")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    page = browser.new_page()
    page.goto(f"http://127.0.0.1:{httpd.server_address[1]}/index.html")
    procs = []
    try:
        proc, port, info = _launch(exe, tmp_path / "as-the-app")
        procs.append(proc)
        client = cdp_login.CDP(info["webSocketDebuggerUrl"])                       # control: the app gets in
        assert "product" in client.send("Browser.getVersion")
        client.sock.close()
        assert page.evaluate(ATTACK, [info["webSocketDebuggerUrl"], port]) == {"opened": False, "read": None}

        proc, port, info = _launch(exe, tmp_path / "wide-open", "--remote-allow-origins=*")
        procs.append(proc)
        assert page.evaluate(ATTACK, [info["webSocketDebuggerUrl"], port])["opened"] is True
    finally:
        page.close()
        httpd.shutdown()
        for p in procs:
            p.kill()
            p.wait(10)


# ---------------------------------------------------------------- the files the app keeps

HOSTILE = [b"", b"\x00\xff\xfe garbage", b"{", b"[]", b"null", b"42", b'"text"', b'{"a": {"b": ' * 50,
           b'{"token_type": 5, "access_token": null, "refresh_token": [], "expiry_time": "never"}',
           b'{"client_id": {"x": 1}, "access_token": 7, "expires_at": "soon", "refresh_token": {}}',
           json.dumps({"headers": None}).encode(), b"PTDPAPI1\nnot really encrypted"]


def test_broken_or_tampered_session_files_never_crash_the_app(tmp_path, monkeypatch):
    """A session file cut in half, emptied, or with wrong values: the app still opens and every service says
    where it stands (disconnected is fine), instead of an error."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from app.api import Api
    from app.storage import paths
    files = [paths.tidal_session_file(), paths.yt_browser_file(), paths.spotify_session_file(), paths.spotify_app_file()]
    found = []
    for content in HOSTILE:
        for f in files:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(content)
        try:
            api = Api._create()
            status = {s["key"]: s["status"] for s in api.status()}
            json.dumps(api.services())
        except Exception as e:
            found.append(f"{content[:30]!r}: {type(e).__name__}: {e}")
            continue
        if set(status) != {"tidal", "ytmusic", "spotify"}:
            found.append(f"{content[:30]!r}: {status}")
    assert found == []
