# Frequently asked questions

**English** · [Castellano](FAQ.es.md)

- [Using it](#using-it)
- [Safety and privacy](#safety-and-privacy)
- [Windows warnings](#windows-warnings)
- [Services](#services)
- [The project](#the-project)

## Using it

### Is it free? What's the catch?

It's free and there's no catch: no ads, no account of its own, no subscription, and it collects nothing. It's free software under the GPL-3.0, so its code is public and nobody can close it and sell it.

### What can it move?

Playlists and liked songs (Tidal favorites, YouTube Music likes, Spotify Liked Songs), in any direction between Tidal, YouTube Music and Spotify. A playlist can go to several destinations at once, or to a new one. Albums, followed artists and podcasts aren't moved.

### Can it delete my songs?

A transfer only adds songs: it never removes anything, from the source or from the destination. Songs are removed only in **Remove duplicates**, and only after you confirm in a dialog that says what will be removed. Right before removing, the playlist is read again; if it changed in the meantime, nothing is removed.

To see what a transfer would do without changing anything, use **Preview without changes**.

### A song wasn't found, or came marked with "?". Why?

On purpose, the app would rather say "not found" than add the wrong song. A "?" means it found something that may be another version (live, acoustic or remix): it isn't added on its own, and at the end you decide with **+ Add anyway**. [How it decides it's "the same song"](README.md#how-it-decides-its-the-same-song) explains the rules.

### Why is it slow with a big playlist?

It searches one song at a time, with a pause between searches, on purpose: asking a service for thousands of things at once can get an account limited. A big playlist takes minutes. If a service asks for a break, the screen shows a countdown; if the break is long, the app stops, tells you until when, and next time continues from where it stopped instead of starting over.

### My transfer stopped halfway. Do I start over?

No. What was already searched is kept for 7 days. Transfer the same playlist to the same destination again and it continues from there; the screen tells you so. Once the app starts writing to a playlist, Cancel is hidden so a playlist is never left half-filled.

### How do I uninstall it?

There's no installer. Use **Settings › Erase everything** (it removes your sessions, history and settings from this computer; your playlists aren't touched), close the app and delete its folder.

## Safety and privacy

### Does the app see my passwords?

No. You sign in on each service's own page:

- **Tidal:** you confirm a code on Tidal's site.
- **Spotify:** Spotify's official sign-in, through the app you create in its dashboard.
- **YouTube Music:** your browser opens with a separate profile; you sign in there, and the app keeps that profile's youtube.com cookies. Your normal profile isn't used. **Firefox is the exception:** the app reads (without changing anything) the youtube.com cookies of your normal Firefox profile.

### Where is my data, and who can see it?

Only on your computer, in `%LOCALAPPDATA%\PlaylistTransfer`. The app has no servers and no analytics: it only talks to the music services you connect. Your sessions are encrypted with Windows, tied to your Windows user. [SECURITY.md](SECURITY.md) lists every file.

### How do I know it does what it says?

The code is public, and every download is built by GitHub Actions from it, with a public log and a SHA-256 checksum you can compare (and, from v0.4.4, a provenance attestation you can check with the GitHub CLI). [TESTING.md](TESTING.md) explains how it's tested, including a check with real accounts before each release.

## Windows warnings

### Windows says it may be dangerous. Is it a virus?

No: Windows warns about it because it isn't digitally signed yet. A signature costs money every year, and the free program for open source projects it applied to (SignPath Foundation) asked for more public visibility first. The README's [Windows warnings](README.md#windows-warnings) explains each warning and how to check your download (checksum, build log, VirusTotal).

### Smart App Control blocks it and there's no "Run anyway". What can I do?

Smart App Control only lets signed programs or programs Microsoft already knows run, with no exception for a single one. You can wait for a signed version, or turn Smart App Control off yourself. It's your call: we don't ask you to lower your computer's protection for this app.

### Does it work on Windows 10? Mac? Linux? My phone?

It's made for Windows 10 and 11, and tested on Windows 11. It needs Microsoft Edge WebView2, which an updated Windows already has. There's no version for Mac, Linux or phones.

## Services

### Why does Spotify need Premium and my own app?

Those are Spotify's rules since 2026, not the app's: the owner of a developer app needs Premium, and each app has up to 5 users. The app walks you through creating yours in **Connections › Spotify › Set up**; it's free.

### Is this allowed by the services?

Spotify is used through its official API, with the app you create. Tidal and YouTube Music are used through two **unofficial** community libraries: [tidalapi](https://github.com/EbbLabs/python-tidal) and [ytmusicapi](https://github.com/sigma67/ytmusicapi). They aren't made or endorsed by those services, and a change on their side can stop them from working. A service could also limit an account that uses tools like this. The app only works with your own library, signed in as you, at a slow pace. Read each service's terms if you have doubts: using the app is your decision. PlaylistTransfer isn't affiliated with Tidal, Google or Spotify.

### A service changed and something stopped working.

It can happen, especially with Tidal and YouTube Music. Every release is checked with real accounts first. If something breaks, [open an issue](../../issues/new/choose).

### Will you add Apple Music, Deezer or Amazon Music?

Not for now. The app is built so a service is one connector, without touching the rest. If you'd use one, say so in [an idea](../../issues/new/choose).

### Why not a website instead of an `.exe`?

A website would need servers holding your music sessions. Keeping everything on your computer is the point.

## The project

### Who makes it?

Emmanuel Gaitan, a QA professional. It's also a portfolio project: [TESTING.md](TESTING.md) shows how it's tested, from the risks to every bug found.

### Can I help?

Yes: reporting what doesn't work (with the [bug form](../../issues/new/choose)) is already a big help. Ideas are welcome too. Code contributions are under the same license, GPL-3.0 or later.

### I found a security problem.

Please don't post it in a public issue: [SECURITY.md](SECURITY.md) explains how to report it privately.
