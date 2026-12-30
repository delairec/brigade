import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.inbox.inbox_locations import (
    DISMISSED_EVENT,
    INBOX_DIRECTORY,
    RECORDED_EVENT,
    SIGNALS_FILE,
    SIGNALS_SCHEMA_VERSION,
)
from brigade.inbox.name_signal import name_signal
from brigade.system.instant_formats import ISO_INSTANT_FORMAT
from brigade.system.validate_document import DocumentInvalid, Field, validate_document

NEW_STATUS = "new"
DISMISSED_STATUS = "dismissed"
LINE_SHAPE = {
    "schema_version": Field((int,), values=(SIGNALS_SCHEMA_VERSION,)),
    "ts": Field((str,)),
    "event": Field((str,), values=(RECORDED_EVENT, DISMISSED_EVENT)),
    "fingerprint": Field((str,)),
}
DISMISSAL_SHAPE = {**LINE_SHAPE, "settled": Field((bool,), optional=True)}
RECORDING_SHAPE = {
    **LINE_SHAPE,
    "kind": Field((str,)),
    "project": Field((str,), nullable=True),
    "evidence": Field((dict,)),
}
SHAPES_BY_EVENT = {RECORDED_EVENT: RECORDING_SHAPE, DISMISSED_EVENT: DISMISSAL_SHAPE}


@dataclass(frozen=True)
class Signal:
    id: str
    fingerprint: str
    kind: str
    project: str | None
    count: int
    age_s: int
    status: str
    evidence: dict
    settled_at: str | None = None


@dataclass(frozen=True)
class _Recordings:
    first: datetime
    count: int
    last: dict


@dataclass(frozen=True)
class _FoldedInbox:
    recordings: dict[str, _Recordings] = field(default_factory=dict)
    dismissed: set[str] = field(default_factory=set)
    settled: dict[str, str] = field(default_factory=dict)


def _read_instant(timestamp: str) -> datetime:
    try:
        return datetime.strptime(timestamp, ISO_INSTANT_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        raise DocumentInvalid(f"ts {timestamp!r} is not an ISO 8601 UTC instant") from None


def _read_line(path: Path, number: int, text: str) -> tuple[dict, datetime]:
    try:
        line = json.loads(text)
        validate_document(line, LINE_SHAPE)
        validate_document(line, SHAPES_BY_EVENT[line["event"]])
        instant = _read_instant(line["ts"])
    except json.JSONDecodeError:
        raise BrigadeError(f"{path}:{number}: is not JSON") from None
    except DocumentInvalid as error:
        raise BrigadeError(f"{path}:{number}: {error}") from None
    return line, instant


def _fold_recording(folded: _FoldedInbox, line: dict, instant: datetime) -> None:
    fingerprint = line["fingerprint"]
    if folded.settled.pop(fingerprint, None) is not None:
        folded.dismissed.discard(fingerprint)
        folded.recordings.pop(fingerprint, None)
    earlier = folded.recordings.get(fingerprint, _Recordings(first=instant, count=0, last=line))
    folded.recordings[fingerprint] = _Recordings(first=earlier.first, count=earlier.count + 1, last=line)


def _fold_dismissal(folded: _FoldedInbox, line: dict) -> None:
    folded.dismissed.add(line["fingerprint"])
    if line.get("settled", False):
        folded.settled[line["fingerprint"]] = line["ts"]


def _describe(folded: _FoldedInbox, fingerprint: str, now: datetime) -> Signal:
    recordings = folded.recordings[fingerprint]
    last = recordings.last
    return Signal(
        id=name_signal(fingerprint),
        fingerprint=fingerprint,
        kind=last["kind"],
        project=last["project"],
        count=recordings.count,
        age_s=int((now - recordings.first).total_seconds()),
        status=DISMISSED_STATUS if fingerprint in folded.dismissed else NEW_STATUS,
        evidence=last["evidence"],
        settled_at=folded.settled.get(fingerprint),
    )


def read_inbox(state_root: Path, now: datetime) -> tuple[Signal, ...]:
    path = state_root / INBOX_DIRECTORY / SIGNALS_FILE
    if not path.is_file():
        return ()
    folded = _FoldedInbox()
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line, instant = _read_line(path, number, text)
        if line["event"] == DISMISSED_EVENT:
            _fold_dismissal(folded, line)
        else:
            _fold_recording(folded, line, instant)
    return tuple(_describe(folded, fingerprint, now) for fingerprint in folded.recordings)
