"""Checks, in a real pywebview window, that a page from somewhere else can't use the app's API.

pywebview hands the API to whatever page the window shows and never checks where a call comes from: a link
or an .html file dropped on the window could use it. `app.main.guard_navigation` cancels every navigation
away from the app. For each foreign page (another local server, standing in for any website, and a local
.html file), this runs a small window twice, each in its own process:

The website is opened by the page itself (a link, or script); the .html file by the browser, as when a file is
dropped on the window (Chromium never lets a web page open a file:// address by itself).

- without the guard: the foreign page must reach the API (the negative control: the check can see it);
- with the guard: it must not, and the app's own page must still load and reach it.

It opens windows, so it runs on GitHub Actions' Windows machine, not on the author's PC. Exit code 0 only if
all of that holds. Usage: py tools/navigation_check.py
"""
from __future__ import annotations

import http.server
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOREIGN = """<!doctype html><title>foreign</title><script>
const call = () => window.pywebview && window.pywebview.api && window.pywebview.api.ping('foreign page');
window.addEventListener('pywebviewready', call);
setTimeout(call, 1500);
</script>foreign page"""


def probe(target: str, guard: bool) -> int:
    """One window: its own page, then a navigation to `target`. Prints what reached the API."""
    sys.path.insert(0, str(ROOT))
    import webview

    calls: list[str] = []

    class Api:
        def ping(self, who):
            calls.append(who)
            return "pong"

    folder = Path(tempfile.mkdtemp())
    (folder / "foreign.html").write_text(FOREIGN, encoding="utf-8")
    if target == "http":
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(folder), **k)  # noqa: E731
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        foreign_url = f"http://127.0.0.1:{server.server_address[1]}/foreign.html"
    else:
        foreign_url = (folder / "foreign.html").as_uri()
    own = folder / "own" / "index.html"
    own.parent.mkdir()
    own.write_text(f"""<!doctype html><title>own</title><script>
window.addEventListener('pywebviewready', () => {{
  window.pywebview.api.ping('own page');
  if ({'true' if target == 'http' else 'false'}) setTimeout(() => {{ location.href = {foreign_url!r}; }}, 800);
}});
</script>own page""", encoding="utf-8")

    window = webview.create_window("navigation check", url=str(own), js_api=Api(), width=480, height=280)
    if guard:
        from app.main import guard_navigation
        guard_navigation(window)
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False

    def watch():
        end = time.time() + 20
        if target == "file":                   # like a file dropped on the window: the browser navigates
            while time.time() < end and "own page" not in calls:
                time.sleep(0.2)
            time.sleep(0.8)
            window.load_url(foreign_url)
        while time.time() < end and "foreign page" not in calls:
            time.sleep(0.2)
        time.sleep(1)
        window.destroy()

    webview.start(watch, private_mode=True)
    print("CALLS", ",".join(calls) or "-")
    return 0


def run(target: str, guard: bool) -> list[str]:
    r = subprocess.run([sys.executable, __file__, "--probe", target, "guard" if guard else "open"],
                       capture_output=True, text=True, timeout=120)
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("CALLS ")), "CALLS ?")
    return [c for c in line[6:].split(",") if c not in ("-", "")]


def main() -> int:
    if "--probe" in sys.argv:
        i = sys.argv.index("--probe")
        return probe(sys.argv[i + 1], sys.argv[i + 2] == "guard")
    ok = True
    for target in ("http", "file"):
        open_calls = run(target, guard=False)
        guarded = run(target, guard=True)
        control = "foreign page" in open_calls
        blocked = "foreign page" not in guarded and "own page" in guarded
        print(f"{target:5} without the guard, the foreign page reached the API: {control} (must be True)")
        print(f"{target:5} with the guard, it was stopped and the app's page still worked: {blocked} (must be True)")
        ok = ok and control and blocked
    print("OK: the window never hands the API to another page" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
