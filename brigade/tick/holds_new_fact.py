from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.ledger_entry import LedgerEntry


def holds_new_fact(entries: tuple[LedgerEntry, ...], known: int) -> bool:
    held = {entry.event.fingerprint for entry in entries[:known] if isinstance(entry.event, InboxRecorded)}
    return any(
        not isinstance(entry.event, InboxRecorded) or entry.event.fingerprint not in held for entry in entries[known:]
    )
