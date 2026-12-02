"""Transfer engine with fake services: what the script did, with events."""
from __future__ import annotations

import threading

import pytest

from app.core.transfer import ALREADY, ALREADY_THERE, Cancelled, Target, run_transfer, summary
from tests.fakes import FakeService, S


@pytest.fixture
def services():
    tidal = FakeService("tidal", "Tidal")
    tidal.add_playlist("src", "Favoritas", [
        S("Take On Me", "a-ha", dur=225, id="t1"),
        S("Mr. Blue Sky", "Electric Light Orchestra", dur=303, id="t2"),
        S("Hallelujah", "Jeff Buckley", dur=414, id="t3"),
        S("Bohemian Rhapsody", "Queen", dur=354, id="t4"),
        S("Take On Me", "a-ha", dur=225, id="t1b"),          # repeated in the source
    ])
    yt = FakeService("ytmusic", "YouTube Music", catalog=[
        S("Take On Me (Official Video)", "a-ha", dur=244, id="y-tom"),
        S("Mr. Blue Sky", "Electric Light Orchestra", dur=304, id="y-blue"),
        S("Hallelujah", "Leonard Cohen", dur=279, id="y-cohen"),
        S("Bohemian Rhapsody (Live Aid 1985)", "Queen", dur=356, id="y-boh-live"),
    ])
    yt.add_playlist("dst", "Favoritas", [S("Mr. Blue Sky - 2012 Remaster", "Electric Light Orchestra", dur=304, id="y-blue-old")])
    return tidal, yt


def collect():
    events = []
    return events, events.append


def test_events_follow_each_song_live(services):
    tidal, yt = services
    events, emit = collect()
    run_transfer(tidal, yt, "src", [Target("Favoritas", "dst")], dry_run=True, emit=emit)
    kinds = [e["type"] for e in events]
    assert kinds[0] == "source" and events[0]["total"] == 5
    assert kinds.count("searching") == 5 and kinds.count("track") == 5
    searching = [e["n"] for e in events if e["type"] == "searching"]
    assert searching == [1, 2, 3, 4, 5]
    assert kinds[-1] == "target"


def test_statuses_and_alternatives(services):
    tidal, yt = services
    events, emit = collect()
    res = run_transfer(tidal, yt, "src", [Target("Favoritas", "dst")], dry_run=True, emit=emit)
    by_n = {t.n: t for t in res.tracks}
    assert by_n[1].status == "ok" and by_n[1].match.id == "y-tom"
    assert by_n[3].status == "no_encontrado" and by_n[3].match is None          # Cohen ≠ Buckley
    assert [a.id for a in by_n[3].alternatives] == ["y-cohen"]                  # but it is offered
    assert by_n[4].status == "dudoso_omitido" and by_n[4].match.id == "y-boh-live"   # there's only a live one: not added on its own
    track3 = next(e for e in events if e["type"] == "track" and e["n"] == 3)
    assert track3["alternatives"][0]["artist"] == "Leonard Cohen"
    # number 5 is "Take On Me" again in the source: it used to count as ✓ added (and was added only once)
    assert by_n[5].status == "repetido"
    assert {"type": "repeated", "n": 5, "of": 1} in events
    assert summary(res) == {"ok": 2, "doubtful": 0, "skipped": 1, "not_found": 1, "repeated": 1, "total": 5}


def test_dry_run_changes_nothing(services):
    tidal, yt = services
    before = {k: (n, list(s)) for k, (n, s) in yt.playlists.items()}
    res = run_transfer(tidal, yt, "src", [Target("Favoritas", "dst"), Target("Nueva")], dry_run=True)
    assert yt.calls == [] and yt.playlists == before
    new = res.targets[1]
    assert new.target.id is None and not new.created and len(new.added) == 2


def test_real_transfer_adds_only_what_is_missing(services):
    tidal, yt = services
    events, emit = collect()
    res = run_transfer(tidal, yt, "src", [Target("?", "dst")], emit=emit)
    t = res.targets[0]
    assert t.target.name == "Favoritas"                                          # the destination's real name
    assert [s.id for s in t.added] == ["y-tom"]                                  # neither Cohen nor the live one (?)
    assert [(m.id, w.id, why) for m, w, why in t.versions] == [("y-blue", "y-blue-old", ALREADY_THERE)]
    assert yt.calls == [("add", "dst", ["y-tom"])]
    already = [e for e in events if e["type"] == "already"]
    assert [(e["n"], e["as"]["title"]) for e in already] == [(2, "Mr. Blue Sky - 2012 Remaster")]


def test_new_playlist_is_created_only_if_there_is_something_to_add(services):
    tidal, yt = services
    res = run_transfer(tidal, yt, "src", [Target("De Tidal")])
    assert res.targets[0].created and ("create", "De Tidal") in yt.calls
    assert res.targets[0].url.endswith(res.targets[0].target.id)

    empty = FakeService("tidal", "Tidal")
    empty.add_playlist("x", "Nada", [S("Hallelujah", "Jeff Buckley", dur=414)])
    yt.calls.clear()
    res = run_transfer(empty, yt, "x", [Target("Vacía")])
    assert not res.targets[0].created and yt.calls == []


def test_duplicates_in_the_source_are_added_once(services):
    tidal, yt = services
    res = run_transfer(tidal, yt, "src", [Target("Nueva")])
    ids = [s.id for s in res.targets[0].added]
    assert ids.count("y-tom") == 1


def test_several_targets(services):
    tidal, yt = services
    yt.add_playlist("dst2", "Otra", [])
    res = run_transfer(tidal, yt, "src", [Target("a", "dst"), Target("b", "dst2")])
    assert [len(t.added) for t in res.targets] == [1, 2]


def test_cancel_during_search_changes_nothing(services):
    tidal, yt = services
    cancel = threading.Event()

    def emit(e):
        if e["type"] == "track" and e["n"] == 2:
            cancel.set()
    with pytest.raises(Cancelled):
        run_transfer(tidal, yt, "src", [Target("Nueva")], emit=emit, cancel=cancel)
    assert yt.calls == []


def test_thresholds_from_preferences(services):
    tidal, yt = services
    res = run_transfer(tidal, yt, "src", [Target("x", "dst")], dry_run=True, score_ok=0.99, score_min=0.0)
    assert {t.status for t in res.tracks} <= {"ok", "dudoso_omitido", "no_encontrado"}
    assert sum(t.status == "dudoso_omitido" for t in res.tracks) >= 2


def test_needs_a_target(services):
    tidal, yt = services
    with pytest.raises(ValueError):
        run_transfer(tidal, yt, "src", [])


def test_already_constant():
    assert ALREADY == "ya_estaba"


# ---------------------------------------------------------------- the user decides the "?"

def test_doubtful_are_not_added_when_the_user_says_so(services):
    tidal, yt = services
    events, emit = collect()
    res = run_transfer(tidal, yt, "src", [Target("x", "dst")], emit=emit, include_doubtful=False)
    by_n = {t.n: t for t in res.tracks}
    assert by_n[4].status == "dudoso_omitido" and by_n[4].match.id == "y-boh-live"   # left for "+ Add anyway"
    assert yt.calls == [("add", "dst", ["y-tom"])]                                   # the live one wasn't added
    assert next(e for e in events if e["type"] == "track" and e["n"] == 4)["status"] == "dudoso_omitido"
    assert summary(res)["skipped"] == 1 and summary(res)["doubtful"] == 0


def test_by_default_doubtful_wait_for_the_user(services):
    """The "?" are never added on their own: the user decides at the end ("+ Add anyway")."""
    tidal, yt = services
    run_transfer(tidal, yt, "src", [Target("x", "dst")])
    assert yt.calls == [("add", "dst", ["y-tom"])]
    yt.calls.clear()
    run_transfer(tidal, yt, "src", [Target("x", "dst")], include_doubtful=True)     # the engine still allows it
    assert yt.calls == [("add", "dst", ["y-boh-live"])]


def test_an_empty_source_is_not_a_successful_transfer(services):
    """An empty source playlist gave "transferred" (without creating anything): now it's a notice, and nothing changes."""
    from app.connectors.base import ConnectorError
    tidal, yt = services
    tidal.add_playlist("vacia", "Para después", [])
    yt.calls.clear()
    with pytest.raises(ConnectorError, match="«Para después» está vacía"):
        run_transfer(tidal, yt, "vacia", [Target("Nueva")])
    assert yt.calls == []


def test_another_version_repeated_in_the_source_is_repeated_not_already_there(services):
    """Another version of the same song higher up in the source: "repeated in the source", not "already
    there" (it wasn't in the destination). It goes only once and the history says the same."""
    tidal, yt = services
    tidal.add_playlist("v", "Con versiones", [S("Take On Me", "a-ha", dur=225, id="a1"),
                                              S("Take On Me (2017 Remaster)", "a-ha", dur=226, id="a2")])
    yt.catalog.append(S("Take On Me", "a-ha", dur=225, id="y-tom-2"))
    yt.search = lambda song: [c for c in yt.catalog if c.id == ("y-tom" if song.id == "a1" else "y-tom-2")]
    events, emit = collect()
    res = run_transfer(tidal, yt, "v", [Target("Nueva")], emit=emit)
    assert [s.id for s in res.targets[0].added] == ["y-tom"]
    assert [e["type"] for e in events if e.get("n") == 2 and e["type"] in ("already", "repeated")] == ["repeated"]
    assert summary(res)["repeated"] == 1


def test_a_song_not_found_has_no_match_in_its_event(services):
    tidal, yt = services
    events, emit = collect()
    run_transfer(tidal, yt, "src", [Target("Favoritas", "dst")], dry_run=True, emit=emit)
    assert next(e for e in events if e["type"] == "track" and e["n"] == 3)["match"] is None


def test_an_existing_playlist_is_never_created_again(services):
    from app.core.transfer import ensure_playlist
    tidal, yt = services
    yt.calls.clear()
    assert ensure_playlist(yt, Target("Favoritas", "dst"), "Tidal") is False and yt.calls == []


def test_already_there_does_not_count_songs_repeated_in_the_source():
    from app.core.transfer import ALREADY_THERE, REPEATED_IN_SOURCE, TargetResult, already_there
    a, b = S("A", "X", id="a"), S("B", "X", id="b")
    t = TargetResult(Target("n", "i"), already=[a], versions=[(a, b, ALREADY_THERE), (b, a, REPEATED_IN_SOURCE)])
    assert already_there(t) == 2


def test_the_same_video_is_never_sent_twice_in_one_add():
    """Two different source songs that find the same video: it is added only once. Since
    ytmusicapi 1.12.4, a request with the same videoId twice fails entirely (duplicates=False)."""
    from app.core.transfer import plan_target
    video = S("Take On Me", "a-ha", id="v1")
    found = [video, S("Take On Me (Remastered)", "a-ha", id="v1"), S("Hunting High and Low", "a-ha", id="v2")]
    to_add, already, versions = plan_target(found, [])
    assert [s.id for s in to_add] == ["v1", "v2"] and len(versions) == 1


# ---------------------------------------------------------------- titles one letter apart

def alike_services(current=()):
    tidal = FakeService("tidal", "Tidal")
    tidal.add_playlist("src", "Rock", [S("Black Knight", "Deep Purple", dur=208, id="t-knight")])
    yt = FakeService("ytmusic", "YouTube Music", catalog=[S("Black Knight", "Deep Purple", dur=208, id="y-knight")])
    yt.add_playlist("dst", "Rock", list(current))
    return tidal, yt


def test_a_title_one_letter_apart_already_there_is_left_to_decide():
    """"Black Night" is there and "Black Knight" was asked for: a typo or another song, the letters can't tell.
    It used to count as already there, with no way to add it."""
    tidal, yt = alike_services([S("Black Night", "Deep Purple", dur=208, id="y-night")])
    events, emit = collect()
    res = run_transfer(tidal, yt, "src", [Target("Rock", "dst")], emit=emit)
    assert [s.id for s in yt.songs("dst")] == ["y-night"]                     # nothing is added on its own
    s = summary(res)
    assert (s["skipped"], s["ok"], s["repeated"]) == (1, 0, 0)
    [e] = [e for e in events if e["type"] == "alike"]
    assert e["n"] == 1 and e["as"]["title"] == "Black Night"
    assert not [e for e in events if e["type"] in ("already", "repeated")]


def test_the_exact_song_wins_over_an_alike_title_before_it():
    tidal, yt = alike_services([S("Black Night", "Deep Purple", dur=208, id="y-night"),
                                S("Black Knight", "Deep Purple", dur=208, id="y-knight")])
    events, emit = collect()
    res = run_transfer(tidal, yt, "src", [Target("Rock", "dst")], emit=emit)
    assert [x.id for x in res.targets[0].already] == ["y-knight"] and summary(res)["skipped"] == 0
    assert [e["type"] for e in events if e["type"] in ("already", "alike")] == ["already"]


def test_two_alike_titles_in_the_source_the_second_is_left_to_decide():
    tidal = FakeService("tidal", "Tidal")
    tidal.add_playlist("src", "Rock", [S("Black Night", "Deep Purple", dur=208, id="t1"),
                                       S("Black Knight", "Deep Purple", dur=208, id="t2")])
    yt = FakeService("ytmusic", "YouTube Music", catalog=[S("Black Night", "Deep Purple", dur=208, id="y1"),
                                                          S("Black Knight", "Deep Purple", dur=208, id="y2")])
    yt.add_playlist("dst", "Rock", [])
    res = run_transfer(tidal, yt, "src", [Target("Rock", "dst")])
    s = summary(res)
    assert [x.id for x in yt.songs("dst")] == ["y1"]
    assert (s["ok"], s["skipped"], s["repeated"]) == (1, 1, 0)
