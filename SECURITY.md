# Security

## Reporting a vulnerability

Please don't describe it in a public issue. Use GitHub's private reporting instead: the repository's **Security** tab → **Report a vulnerability**. Only the author sees it.

If that option isn't there, open an issue that only says you have something to report privately, with no details, and you'll be contacted.

Only the [latest release](../../releases/latest) gets fixes.

## What the app keeps, and where

Everything stays on your computer, in `%LOCALAPPDATA%\PlaylistTransfer\`. The app has no servers of its own and only talks to the music services.

| File or folder | What it is |
|---|---|
| `tidal_session.json` | Your Tidal session |
| `browser.json` | Your YouTube Music session (its youtube.com cookies, read from the sign-in window or, with Firefox, from your Firefox profile) |
| `spotify_app.json`, `spotify_session.json` | The Client ID of the Spotify app you created, and your Spotify session |
| `browser-profiles\` | Separate browser profiles used only to sign in to YouTube Music |
| `historial.sqlite`, `busquedas\`, `preferencias.json` | History, searches saved to resume a transfer, and settings |
| `app.log` | What the app did, to find out what went wrong; it has a size limit |

**The session files are encrypted with Windows (DPAPI)**, tied to your Windows user, since v0.4.4 (a session saved by an older version is encrypted the first time the app reads it). Another Windows user on the same PC, or a copy of the files on another PC, can't read them: the app then asks you to connect again. A program running as you still could, because that's how DPAPI works. That is a known limitation.

The other files (history, saved searches, settings, log) aren't encrypted; they hold no passwords or sessions and are protected like the rest of your Windows user folder. The profiles in `browser-profiles\` are kept by the browser itself.

To remove everything: **Settings › Erase everything**. It leaves the app as it was the first time. Disconnecting a service in **Connections** removes its session only.

## How signing in works

- **YouTube Music:** the app opens your browser with a profile of its own and a debugging port that only listens on `127.0.0.1`, on a random port, while you sign in. It reads that profile's YouTube cookies and closes the browser. Your normal browser profile isn't used. **Firefox is different:** the app makes a temporary copy of your normal Firefox profile's cookie file, keeps only the youtube.com cookies from it, and deletes the copy; if there's no session there, it opens the sign-in page in Firefox. Nothing in that profile is changed.
- **Tidal:** the official device sign-in. You confirm a code on Tidal's site.
- **Spotify:** OAuth with PKCE, using the app you created in Spotify's dashboard. A small server listens on `127.0.0.1:8973` only while you sign in, and it checks the `state` it gets back.

## Dependencies

The libraries the app uses directly are pinned to exact versions in `requirements.txt`. Everything that goes into the `.exe`, including what those libraries bring with them, is locked to exact versions and their hashes in `requirements-build-lock.txt`. GitHub Actions installs it with `--require-hashes`, so a package changed on PyPI stops the build. The GitHub Actions the workflow uses are pinned to exact commits. Dependabot alerts, secret scanning (with push protection) and CodeQL code scanning are on for this repository.

## What was checked in the libraries' code

In December 2026 the code of every library inside the `.exe` was reviewed instead of taken on trust:

- **They are what their authors published.** All 28 packages match the lock's hashes. Eight carry PyPI's proof that their own repository's workflow published them. For the other 20, every published file was compared with the repository's code at the same version: the Python code is identical, file by file (only generated version files aren't in the repositories).
- **The `.exe` holds that code and nothing else.** Its 533 compiled modules were compared with the reviewed sources compiled again: identical. The launcher's code is PyInstaller's own, byte for byte, except a 4-byte build date.
- **Binaries.** Python's and Microsoft's are signed. The unsigned ones were checked: `Python.Runtime.dll` has the same code as the copy pythonnet publishes on NuGet (all 3,696 methods), `ClrLoader.dll` matches its public source, and none of them imports networking, registry or process functions.
- **What the code does.** In the functions the app uses, tidalapi only talks to Tidal and ytmusicapi only sends your cookies to `music.youtube.com`. No library reads browsers, keys or other personal files, and nothing hidden or encoded was found.

Two problems were found and fixed in v0.4.4:

- **pywebview gives the app's API to whatever page the window shows**, and doesn't check where a call comes from. A link or an `.html` file dropped on the window could have used it to remove songs or erase everything. Now the window never leaves the app. It's checked in a real window on GitHub Actions, with a negative control: `tools/navigation_check.py`.
- **tidalapi logs every failed request with its URL**, and the URL carries your Tidal session id. Now `app.log` hides sessions, tokens and cookies, whoever writes them.

Also checked: pywebview's local server only listens on `127.0.0.1` and only serves the interface's folder, and its `/js_api` address runs nothing in this version.

## Trying to break in

Also in December 2026, the app was attacked on purpose from where someone could reach it without already running code on your PC: a web page you visit, a link, and the files the app keeps. Each attempt is a test in [`tests/test_attacks.py`](tests/test_attacks.py), and runs on every change:

- **A web page tries the sign-in browser's debugging port** (open on your PC while you sign in to YouTube Music), even knowing its exact address: it can't connect or read it. A real Edge makes the attempt, with a negative control: launched with `--remote-allow-origins=*`, the page gets in, so the test would notice.
- **A web page tries to read files through the window's local server** (`../` and its encoded forms): nothing outside the interface's folder comes out. Its `/js_api` address, called with the right id, runs nothing, and a test fails if a pywebview update ever plugs something into it.
- **Tricky links** (another site that starts like a music service, `user@host`, `file:`, `javascript:`, another port): none opens. **One problem was found and fixed:** a music-service link with a space, a quote or a control character passed the check, and links go to the browser's command line, where that could pass for another argument. Only the app's own page can ask to open a link, so nobody could use it; now those links are refused.
- **Broken or tampered session files** (empty, cut in half, wrong types, fake encryption marker): the app still opens and every service says where it stands.
- Already covered by older tests: the Spotify sign-in refuses an answer with another `state` and only listens on `127.0.0.1`; nothing a service returns runs as code; odd values sent to the API never crash it.

Not covered: WebView2 (the browser inside the window, updated by Microsoft), the parts of the libraries the app doesn't use, and anything like a professional penetration test.

## Checking a download

The `.exe` isn't digitally signed yet. The README's [Windows warnings](README.md#windows-warnings) explain how to check that a download is the one built by GitHub Actions from this code.

From v0.4.4 on, every release zip also has a provenance attestation, signed through GitHub and Sigstore. With the [GitHub CLI](https://cli.github.com/), `gh attestation verify PlaylistTransfer-<version>-windows.zip --repo On33-3/PlaylistTransfer` checks that the zip was built by this repository's workflow, from its code, and shows which commit.
