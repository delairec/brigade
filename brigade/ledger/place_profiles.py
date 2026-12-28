import dataclasses

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.run_finished import RunFinished
from brigade.ledger.run_profiled import RunProfiled


def place_profiles(entries: tuple[LedgerEntry, ...]) -> tuple[LedgerEntry, ...]:
    finished_at = {
        (entry.event.run, entry.event.segment): entry.instant
        for entry in entries
        if isinstance(entry.event, RunFinished)
    }
    return tuple(
        dataclasses.replace(entry, instant=finished_at[(entry.event.run, entry.event.segment)])
        for entry in entries
        if isinstance(entry.event, RunProfiled) and (entry.event.run, entry.event.segment) in finished_at
    )
