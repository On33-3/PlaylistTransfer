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

## Checking a download

The `.exe` isn't digitally signed yet. The README's [Windows warnings](README.md#windows-warnings) explain how to check that a download is the one built by GitHub Actions from this code.

From v0.4.4 on, every release zip also has a provenance attestation, signed through GitHub and Sigstore. With the [GitHub CLI](https://cli.github.com/), `gh attestation verify PlaylistTransfer-<version>-windows.zip --repo On33-3/PlaylistTransfer` checks that the zip was built by this repository's workflow, from its code, and shows which commit.
