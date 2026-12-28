import dataclasses
from datetime import datetime

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.run_profiled import RunProfiled


def place_profiles(entries: tuple[LedgerEntry, ...]) -> tuple[LedgerEntry, ...]:
    return tuple(
        dataclasses.replace(entry, instant=datetime.fromisoformat(entry.event.finished_at))
        for entry in entries
        if isinstance(entry.event, RunProfiled) and entry.event.finished_at is not None
    )
