"""Transfer: start, add later what the person decides, and record it in the history."""
from __future__ import annotations

import logging
import sqlite3

from app.api.base import ApiBase, _artist, _number, _remember
from app.connectors import registry
from app.connectors.base import Connector, ConnectorError
from app.core.matching import DOUBTFUL, NOT_FOUND, OK
from app.core.transfer import (ALIKE_TITLE, ALREADY, ALREADY_THERE, DOUBTFUL_SKIPPED, REPEATED, REPEATED_IN_SOURCE,
                               PartialTransfer, Target, TargetResult, TransferResult, already_there, ensure_playlist,
                               plan_target, run_transfer, song_dict, summary)
from app.i18n import t as tr
from app.jobs import unexpected_message
from app.storage.history import Operation, TrackRecord
from app.storage.progress import SearchProgress

log = logging.getLogger(__name__)


class TransfersApi(ApiBase):

    def start_transfer(self, source: str, target: str, source_id: str, targets: list[dict], dry_run: bool = False) -> dict:
        """The "?" (may be another version) are not added on their own: the user decides at the end with
        `add_doubtful`."""
        if not (isinstance(source, str) and isinstance(target, str) and isinstance(source_id, str)
                and isinstance(targets, list) and all(isinstance(x, dict) for x in targets)):
            return {"error": tr("err.bad_request")}
        if source == target:
            return {"error": tr("err.same_service")}
        if not targets:
            return {"error": tr("err.choose_target")}
        p = self._prefs()

        def work(emit, cancel):
            src, dst = self._connector(source), self._connector(target)
            tgts = [Target(str(x.get("name") or "").strip() or tr("playlist.default_name"), x.get("id") or None) for x in targets]
            try:
                result = run_transfer(src, dst, source_id, tgts, dry_run=bool(dry_run), emit=emit, cancel=cancel,
                                      score_ok=p["score_ok"], score_min=p["score_min"],
                                      progress=SearchProgress(self._data_dir / "busquedas", source, source_id, target))
            except PartialTransfer as partial:          # what was already moved stays in the history
                if not partial.result.dry_run:
                    self._record_transfer(partial.result)
                cause = partial.__cause__
                detail = str(cause) if isinstance(cause, ConnectorError) else unexpected_message(cause)
                raise ConnectorError(tr("err.partial_transfer", name=partial.failed, detail=detail)) from cause
            if not result.dry_run:
                self._record_transfer(result)
            key = f"transfer-{next(self._ids)}"
            _remember(self._transfers, key, result)      # for "add another artist's version"
            return {"transfer": key, "source_name": result.source_name, "dry_run": result.dry_run, **self._outcome(result)}

        return self._start("transfer", work)

    @staticmethod
    def _outcome(result: TransferResult) -> dict:
        """The counts on the result screen (they change if something is added later)."""
        return {"summary": summary(result),
                "targets": [{"name": t.target.name, "id": t.target.id, "url": t.url, "added": len(t.added),
                             "already": len(t.already), "versions": already_there(t) - len(t.already),
                             "created": t.created}
                            for t in result.targets]}

    def add_alternative(self, transfer: str, n: int, k: int) -> dict:
        """The user chose to add another artist's version (song `n`, alternative `k`)."""
        result = self._transfers.get(transfer) if isinstance(transfer, str) else None
        if result is None or result.dry_run:
            return {"error": tr("err.transfer_gone")}
        n, k = _number(n), _number(k)
        track = next((t for t in result.tracks if t.n == n), None) if n is not None else None
        if track is None or k is None or not (0 <= k < len(track.alternatives)):
            return {"error": tr("err.version_not_found")}
        if track.status != NOT_FOUND:        # one was already chosen: a song is not added twice
            return {"error": tr("err.version_not_found")}
        alt = track.alternatives[k]

        def work(emit, cancel):
            dst = self._connector(result.target_service)
            done = []
            for t in result.targets:
                self._ensure_playlist(dst, t, result)
                dst.add(t.target.id, [alt])
                t.added.append(alt)
                done.append(t.target.name)
                self._amend_history(t, [TrackRecord(track.n, OK, track.source.title, _artist(track.source), alt.title, _artist(alt))],
                                    added=1, not_found=-1)
            track.status, track.match = OK, alt
            return {"added": song_dict(alt), "names": done, **self._outcome(result)}
        return self._start("alternative", work)

    def add_doubtful(self, transfer: str, ns: list[int]) -> dict:
        """The user chose to add "?" songs anyway that hadn't been added (one or all).
        Before adding it reads each destination again: what is already there is not added twice."""
        result = self._transfers.get(transfer) if isinstance(transfer, str) else None
        if result is None or result.dry_run:
            return {"error": tr("err.transfer_gone")}
        if not isinstance(ns, list):
            return {"error": tr("err.bad_request")}
        wanted = {n for n in map(_number, ns) if n is not None}
        tracks = [t for t in result.tracks if t.n in wanted and t.status == DOUBTFUL_SKIPPED and t.match]
        if not tracks:
            return {"error": tr("err.version_not_found")}

        def work(emit, cancel):
            dst = self._connector(result.target_service)
            added_total = already_total = 0
            added_ns: set[int] = set()
            for t in result.targets:
                # One with an alike title is only pending where that title was: elsewhere it was added
                alike = {id(m) for m, _, why in t.versions if why == ALIKE_TITLE}
                here = [x for x in tracks if x.before_alike is None or id(x.match) in alike]
                if not here:
                    continue
                current: list = []
                if t.target.id is not None:
                    _, current = dst.read(t.target.id)
                to_add, already, versions = plan_target([x.match for x in here], current, alike_too=True)
                if to_add:
                    self._ensure_playlist(dst, t, result)
                    dst.add(t.target.id, to_add)
                present = {id(m) for m in to_add}
                records = [TrackRecord(x.n, DOUBTFUL if id(x.match) in present else ALREADY, x.source.title,
                                       _artist(x.source), x.match.title, _artist(x.match), round(x.score, 3))
                           for x in here]
                decided = {id(x.match) for x in here}
                t.versions = [v for v in t.versions if v[2] != ALIKE_TITLE or id(v[0]) not in decided]
                t.added.extend(to_add)
                t.already.extend(already)
                t.versions.extend(versions)
                self._amend_history(t, records, added=len(to_add), doubtful=len(to_add),
                                    already=len(already) + len(versions), skipped=-len(here))
                added_total += len(to_add)
                added_ns |= {x.n for x in here if id(x.match) in present}
                already_total += len(already) + len(versions)
            for x in tracks:              # they are not offered again
                x.status = DOUBTFUL
            return {"ns": [x.n for x in tracks], "added_ns": sorted(added_ns), "added": added_total,
                    "already": already_total,
                    "url": next((t.url for t in result.targets if t.url), None), **self._outcome(result)}
        return self._start("add_doubtful", work)

    @staticmethod
    def _ensure_playlist(dst: Connector, t: TargetResult, result: TransferResult) -> None:
        """When adding later (a "?" or another artist): if the new playlist wasn't created because there
        was nothing to add, it is created now."""
        if ensure_playlist(dst, t.target, registry.name(result.source_service)):
            t.created, t.url = True, dst.url(t.target.id)

    @staticmethod
    def _transfer_op(result: TransferResult, t: TargetResult, **counts) -> Operation:
        """The history operation for one destination playlist of a transfer."""
        return Operation(kind="transfer", source=result.source_service, source_name=result.source_name,
                         target=result.target_service, target_name=t.target.name, target_url=t.url, **counts)

    @classmethod
    def _transfer_operations(cls, result: TransferResult) -> list[tuple[Operation, list[TrackRecord]]]:
        """One operation per destination playlist, with each song's status for that playlist.
        The history and the report both use it, so they say exactly the same."""
        s = summary(result)
        out = []
        for t in result.targets:
            already_ids = {id(m) for m in t.already} | {id(m) for m, _, why in t.versions if why == ALREADY_THERE}
            repeated_ids = {id(m) for m, _, why in t.versions if why == REPEATED_IN_SOURCE}
            alike_ids = {id(m) for m, _, why in t.versions if why == ALIKE_TITLE}
            tracks = []
            for track in result.tracks:
                status = track.status
                if track.before_alike is not None and id(track.match) not in alike_ids:
                    status = track.before_alike      # here it was added: the alike title is in another destination
                if track.match is not None and id(track.match) in already_ids:
                    status = ALREADY
                elif track.match is not None and id(track.match) in repeated_ids:
                    status = REPEATED
                tracks.append(TrackRecord(track.n, status, track.source.title, _artist(track.source),
                                          track.match.title if track.match else None, _artist(track.match) or None,
                                          round(track.score, 3)))
            op = cls._transfer_op(result, t, added=len(t.added), already=already_there(t),
                                  doubtful=s["doubtful"], not_found=s["not_found"],
                                  skipped=sum(1 for x in tracks if x.status == DOUBTFUL_SKIPPED))
            out.append((op, tracks))
        return out

    def _record_transfer(self, result: TransferResult) -> None:
        """The history is a record: if it can't be written, the transfer still went fine."""
        for t, (op, tracks) in zip(result.targets, self._transfer_operations(result)):
            try:
                t.history_id = self._history.record(op, tracks)
            except (sqlite3.Error, OSError):
                log.exception("Couldn't save to the history")

    def _amend_history(self, t: TargetResult, tracks: list[TrackRecord], **deltas: int) -> None:
        """What is added later is part of the same transfer: it corrects its row instead of adding another."""
        if t.history_id is None:
            return
        try:
            self._history.amend(t.history_id, tracks, **deltas)
        except (sqlite3.Error, OSError):
            log.exception("Couldn't save to the history")
