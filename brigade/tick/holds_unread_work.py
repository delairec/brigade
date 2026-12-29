from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_pr_opened import MilestonePrOpened
from brigade.tick.build_snapshot import Snapshot
from brigade.waves.summarize_waves import summarize_waves


def _list_open_waves(entries: tuple[LedgerEntry, ...], projects: frozenset[str]) -> set[str]:
    return {
        summary.started.wave
        for summary in summarize_waves(entries)
        if summary.is_open and summary.started.project in projects
    }


def _list_delivered_milestones(entries: tuple[LedgerEntry, ...], projects: frozenset[str]) -> set[tuple[str, str]]:
    delivered = set()
    for event in (entry.event for entry in entries):
        if isinstance(event, MilestonePrOpened) and event.project in projects:
            delivered.add((event.project, event.milestone))
        elif isinstance(event, MilestoneClosed):
            delivered.discard((event.project, event.milestone))
    return delivered


def holds_unread_work(entries: tuple[LedgerEntry, ...], projects: frozenset[str], snapshot: Snapshot) -> bool:
    read_milestones = {(milestone.project, milestone.milestone) for milestone in snapshot.milestones}
    return bool(
        _list_open_waves(entries, projects) - {wave.wave for wave in snapshot.waves}
        or _list_delivered_milestones(entries, projects) - read_milestones
    )
