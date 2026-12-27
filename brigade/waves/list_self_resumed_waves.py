from datetime import datetime, timedelta

from brigade.ledger.format_instant import format_instant
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted

FORGE_ACCOUNT_REASON = "forge_account"
SHOWN_FOR = timedelta(hours=24)
NO_TIME = timedelta()


def _is_self_resume(event: object) -> bool:
    return isinstance(event, WaveResumed) and event.by_tick and event.reason == FORGE_ACCOUNT_REASON


def list_self_resumed_waves(entries: tuple[LedgerEntry, ...], now: datetime) -> list[dict]:
    projects = {entry.event.wave: entry.event.project for entry in entries if isinstance(entry.event, WaveStarted)}
    parked_at = {}
    resumed = []
    for entry in entries:
        if isinstance(entry.event, WaveParked):
            parked_at[entry.event.wave] = entry.instant
        if _is_self_resume(entry.event) and now - entry.instant < SHOWN_FOR:
            wave = entry.event.wave
            resumed.append(
                {
                    "wave": wave,
                    "project": projects[wave],
                    "resumed_at": format_instant(entry.instant),
                    "parked_s": int(max(entry.instant - parked_at[wave], NO_TIME).total_seconds()),
                }
            )
    return resumed
