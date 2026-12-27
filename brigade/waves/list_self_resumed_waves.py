from datetime import timedelta

from brigade.ledger.format_instant import format_instant
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted
from brigade.system.instant_formats import COMPACT_INSTANT_FORMAT

FORGE_ACCOUNT_REASON = "forge_account"
NO_TIME = timedelta()


def _is_self_resume(event: object) -> bool:
    return isinstance(event, WaveResumed) and event.by_tick and event.reason == FORGE_ACCOUNT_REASON


def list_self_resumed_waves(entries: tuple[LedgerEntry, ...]) -> list[dict]:
    projects = {entry.event.wave: entry.event.project for entry in entries if isinstance(entry.event, WaveStarted)}
    dismissed = {entry.event.notice for entry in entries if isinstance(entry.event, NoticeDismissed)}
    parked_at = {}
    resumed = []
    for entry in entries:
        if isinstance(entry.event, WaveParked):
            parked_at[entry.event.wave] = entry.instant
        notice = entry.instant.strftime(COMPACT_INSTANT_FORMAT)
        if _is_self_resume(entry.event) and notice not in dismissed:
            wave = entry.event.wave
            resumed.append(
                {
                    "notice": notice,
                    "wave": wave,
                    "project": projects[wave],
                    "resumed_at": format_instant(entry.instant),
                    "parked_s": int(max(entry.instant - parked_at[wave], NO_TIME).total_seconds()),
                }
            )
    return resumed
