"""YouTube Music connector (ytmusicapi, unofficial), with a browser session."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.auth import cdp_login, firefox
from app.auth.browsers import Browser
from app.auth.cdp_login import LoginError
from app.connectors.base import (BATCH, LIKED, RATE_LIMIT_WAITS, Connector, ConnectorError, NotConnectedError, NotOwnerError,
                                 Status, liked_info, require_confirmation)
from app.core.matching import queries_for
from app.core.models import Duplicate, PlaylistInfo, Song
from app.i18n import t as tr
from app.storage.secret import read_secret, write_secret

log = logging.getLogger(__name__)

LOGIN_URL = ("https://accounts.google.com/ServiceLogin?service=youtube&passive=true&continue="
             "https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue%26app%3Ddesktop"
             "%26next%3Dhttps%253A%252F%252Fmusic.youtube.com%252F")
ORIGIN = "https://music.youtube.com"
SESSION_COOKIES = {"__Secure-3PAPISID", "SAPISID"}
LIKED_LIST = "LM"               # YouTube Music's liked songs: read as a list; added by liking
SKIP_PLAYLISTS = {"SE"}         # "Episodes": songs can't be added to it


def sapisid_hash(sapisid: str, origin: str = ORIGIN, ts: int | None = None) -> str:
    """The 'authorization' header YouTube uses. ytmusicapi needs it to recognize a browser session:
    without it, it takes it as OAuth and fails with "oauth_credentials not provided"."""
    ts = str(int(time.time()) if ts is None else ts)
    return f"SAPISIDHASH {ts}_{hashlib.sha1(f'{ts} {sapisid} {origin}'.encode(), usedforsecurity=False).hexdigest()}"


def browser_headers(jar: dict[str, str], user_agent: str, ts: int | None = None) -> str:
    """Headers as text (as you would copy them from the browser), built from YouTube's cookies."""
    sapisid = jar.get("__Secure-3PAPISID") or jar.get("SAPISID")
    if not sapisid:
        raise LoginError(tr("err.google_session_missing"))
    cookie = "; ".join(f"{k}={v}" for k, v in jar.items())
    if "__Secure-3PAPISID" not in jar:   # ytmusicapi looks for this cookie by name
        cookie += f"; __Secure-3PAPISID={sapisid}"
    return "\n".join([
        f"cookie: {cookie}",
        f"authorization: {sapisid_hash(sapisid, ts=ts)}",
        "x-goog-authuser: 0",
        f"user-agent: {user_agent}",
        "accept: */*",
        f"origin: {ORIGIN}",
    ])


def parse_count(count) -> int | None:
    """'1.234 canciones' / '25 songs' / 25 → number."""
    try:
        return int(str(count).replace(".", "").replace(",", "").split()[0]) if count else None
    except (ValueError, IndexError):
        return None


COUNT_IN_DESCRIPTION = re.compile(r"(?:^|•)\s*(\d[\d.,]*) [^\W\d_]{2,}\s*$")


def library_count(p: dict) -> int | None:
    """ytmusicapi only fills "count" when the subtitle has a fixed shape; lists YouTube makes (like Replay,
    "Made for … • 100 songs") come without it although the number is in the description. A rounded number
    ("1,2 K canciones") or none at all stays unknown rather than wrong."""
    count = parse_count(p.get("count"))
    if count is None:
        m = COUNT_IN_DESCRIPTION.search(p.get("description") or "")
        count = parse_count(m.group(1)) if m else None
    return count


class YTMusicConnector(Connector):
    key = "ytmusic"
    name = "YouTube Music"

    def __init__(self, browser_file: Path, profiles_dir: Path, client=None):
        """`client` lets the tests pass a fake YTMusic."""
        self.browser_file = Path(browser_file)
        self.profiles_dir = Path(profiles_dir)
        self.yt = client

    # ---- session

    def _open(self):
        """Opens browser.json and tries the session with a light request. None if it doesn't work.
        A one-off unreadable answer is not an expired session (it happened: reconnecting was asked for no reason).
        The file is encrypted: ytmusicapi gets its text, never the path."""
        from ytmusicapi import YTMusic
        text = read_secret(self.browser_file)
        if text is None:
            return None
        try:
            yt = YTMusic(text)
            self._steady(yt.get_library_playlists, 1)
            return yt
        except Exception as e:
            log.info("YouTube Music rejected the session: %s: %s", type(e).__name__, e)
            return None

    def status(self) -> Status:
        if self.yt is not None:
            return Status.CONNECTED
        if not self.browser_file.exists():
            return Status.DISCONNECTED
        self.yt = self._open()
        return Status.CONNECTED if self.yt is not None else Status.EXPIRED

    def connect(self, browser: Browser | None = None, cancel: threading.Event | None = None) -> None:
        if browser is None:
            raise ConnectorError(tr("err.yt_choose_browser"))
        if browser.is_firefox:
            jar, ua = firefox.login_and_read_cookies(LOGIN_URL, "youtube.com", SESSION_COOKIES, cancel=cancel,
                                                     exe=browser.exe)
        else:
            jar, ua = cdp_login.login_and_read_cookies(browser.exe, browser.name, self.profiles_dir,
                                                       LOGIN_URL, "youtube.com", SESSION_COOKIES, cancel=cancel)
        self.save_session(jar, ua)
        self.yt = self._open()
        if self.yt is None:
            raise ConnectorError(tr("err.yt_session_rejected"))

    def login_steps(self, browser: Browser | None) -> list[str]:
        # With Firefox its own session is used (no separate window opens): the steps are different
        if browser is not None and browser.is_firefox:
            return [f"login.ytmusic_firefox.{i}" for i in range(1, 4)]
        return [f"login.ytmusic.{i}" for i in range(1, 5)]

    def save_session(self, jar: dict[str, str], user_agent: str) -> None:
        import ytmusicapi
        write_secret(self.browser_file, ytmusicapi.setup(filepath=None, headers_raw=browser_headers(jar, user_agent)))

    def disconnect(self) -> None:
        self.browser_file.unlink(missing_ok=True)
        self.yt = None

    def forget_session(self) -> None:
        self.yt = None

    def _ready(self):
        if self.yt is None and self.status() is not Status.CONNECTED:
            raise NotConnectedError(tr("err.not_connected", service=self.name))
        return self.yt

    # ---- ids

    @staticmethod
    def parse_id(value: str) -> str:
        value = (value or "").strip()
        if "://" in value:
            q = parse_qs(urlparse(value).query)
            if "list" in q:
                return q["list"][0]
            raise ConnectorError(tr("err.yt_url_without_list", value=value))
        if not value:
            raise ConnectorError(tr("err.yt_missing_id"))
        return value

    @staticmethod
    def url(playlist_id: str) -> str:
        return f"https://music.youtube.com/playlist?list={LIKED_LIST if playlist_id == LIKED else playlist_id}"

    # ---- reading

    @staticmethod
    def to_song(item: dict) -> Song:
        return Song(title=item.get("title") or "",
                    artists=[a["name"] for a in (item.get("artists") or []) if a.get("name")],
                    album=(item.get("album") or {}).get("name"),
                    duration=item.get("duration_seconds"),
                    id=item.get("videoId"), set_id=item.get("setVideoId"))

    def list_playlists(self) -> list[PlaylistInfo]:
        """Liked songs (first) and the library playlists."""
        liked, out = None, []
        for p in self._steady(self._ready().get_library_playlists, None):
            if p.get("playlistId") == LIKED_LIST:
                liked = library_count(p)
            elif p.get("playlistId") not in SKIP_PLAYLISTS:
                out.append(PlaylistInfo(p["playlistId"], p.get("title") or tr("playlist.untitled"), library_count(p)))
        return [liked_info(liked if liked is not None else self._liked_count())] + out

    def _steady(self, call, *args):
        """Reading a long list is many requests in a row, and YouTube sometimes answers one empty or without
        JSON (ytmusicapi fails parsing it, before looking at the HTTP code). The whole read is retried."""
        for wait in RATE_LIMIT_WAITS:
            try:
                return self.patient(call, *args)
            except json.JSONDecodeError as e:
                log.warning("YouTube Music: unreadable answer (%d characters)", len(e.doc))
                self.pause(wait, "retry")
        return self.patient(call, *args)

    def _liked_count(self) -> int | None:
        """The liked list is automatic: in the library it has no count (it looked empty)."""
        try:
            count = self._ready().get_playlist(LIKED_LIST, limit=1).get("trackCount")
        except Exception as e:
            log.info("YouTube Music: couldn't count the liked songs: %s", e)
            return None
        return count if isinstance(count, int) else None

    def read(self, playlist_id: str) -> tuple[str, list[Song]]:
        # ytmusicapi can't find the songs in YouTube's answer. The mixes YouTube makes (ids RD…) saved to the
        # library are never read like a playlist (seen on 2026-11-27). A normal playlist is sometimes answered
        # without its contents and fine a moment later (seen on 2026-12-09): it's waited for, on screen.
        # The raw error is a whole YouTube answer: the log keeps the start, the user gets a sentence
        waits = () if playlist_id.startswith("RD") else RATE_LIMIT_WAITS
        for attempt in range(len(waits) + 1):
            try:
                pl = self._steady(self._ready().get_playlist, LIKED_LIST if playlist_id == LIKED else playlist_id, None)
                break
            except (KeyError, IndexError, TypeError) as e:
                log.warning("YouTube Music: couldn't read %s: %s: %.200s", playlist_id, type(e).__name__, e)
                if attempt == len(waits):
                    raise ConnectorError(tr("err.yt_mix") if playlist_id.startswith("RD")
                                         else tr("err.playlist_unreadable", service=self.name)) from e
                self.pause(waits[attempt], "retry")
        songs = [self.to_song(t) for t in pl.get("tracks", []) if t.get("title")]
        if playlist_id == LIKED:
            return tr("playlist.liked"), songs
        return pl.get("title") or tr("playlist.untitled"), songs

    def search(self, song: Song) -> list[Song]:
        yt = self._ready()
        found: dict[str, Song] = {}
        for flt in ("songs", "videos"):        # songs first; if it isn't there, videos
            def fetch(q, flt=flt):
                return [self.to_song(item) for item in yt.search(q, filter=flt, limit=10) if item.get("videoId")]
            self.collect(song, queries_for(song), fetch, found)
            if self.good_enough(song, found):
                break
        return list(found.values())

    # ---- writing

    def create(self, name: str, description: str, public: bool = False) -> str:
        pid = self._ready().create_playlist(name, description, privacy_status="PUBLIC" if public else "PRIVATE")
        if not isinstance(pid, str):
            raise ConnectorError(tr("err.yt_create_failed", detail=pid))
        return pid

    def add(self, playlist_id: str, songs: list[Song]) -> None:
        ids = [s.id for s in songs if s.id]
        yt = self._ready()
        if playlist_id == LIKED:
            # Songs are liked one by one. The last one liked ends up on top: they are liked in reverse,
            # so the first of the list ends up first
            for k, vid in enumerate(reversed(ids), 1):
                self.patient(yt.rate_song, vid, "LIKE")
                self.adding(k, len(ids))
                time.sleep(self.search_pause)
            return
        for i in range(0, len(ids), BATCH):
            res = self.patient(lambda: yt.add_playlist_items(playlist_id, ids[i:i + BATCH], duplicates=False))
            if isinstance(res, dict) and res.get("status") not in (None, "STATUS_SUCCEEDED"):
                raise NotOwnerError(tr("err.yt_add_failed", status=res.get("status")))
            self.adding(min(i + BATCH, len(ids)), len(ids))

    def remove(self, playlist_id: str, items: list[Duplicate], *, confirmed: bool = False) -> None:
        """Each occurrence's setVideoId is needed: with the videoId alone every copy would be removed."""
        require_confirmation(confirmed)
        if playlist_id == LIKED:                  # in liked songs each song is there once: it gets unliked
            yt = self._ready()
            for k, d in enumerate(items, 1):
                self.patient(yt.rate_song, d.song.id, "INDIFFERENT")
                self.removing(k, len(items))
                time.sleep(self.search_pause)
            return
        payload = [{"videoId": d.song.id, "setVideoId": d.song.set_id}
                   for d in items if d.song.id and d.song.set_id]
        if len(payload) < len(items):
            raise ConnectorError(tr("err.yt_missing_set_id"))
        yt = self._ready()
        for i in range(0, len(payload), BATCH):
            yt.remove_playlist_items(playlist_id, payload[i:i + BATCH])
            self.removing(min(i + BATCH, len(payload)), len(payload))
