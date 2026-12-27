from datetime import UTC, datetime

from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.wave_resumed import WaveResumed
from brigade.waves.forge_account_record import ForgeAccountRecord

FORGE_ACCOUNT_REASON = "forge_account"
BEFORE_ANY_EVENT = datetime.min.replace(tzinfo=UTC)


def is_forge_account_unavailable(entries: tuple[LedgerEntry, ...], record: ForgeAccountRecord) -> bool:
    unavailable = [entry.instant for entry in entries if isinstance(entry.event, ForgeAccountUnavailable)]
    resumed = [
        entry.instant
        for entry in entries
        if isinstance(entry.event, WaveResumed) and entry.event.reason == FORGE_ACCOUNT_REASON
    ]
    return (
        bool(unavailable)
        and len(unavailable) != record.unavailabilities_answered
        and max(unavailable) > max(resumed, default=BEFORE_ANY_EVENT)
    )
