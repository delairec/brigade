from brigade.ledger.action_series import FAILURES_BEFORE_HOLD
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.tick_action_failed import TickActionFailed


def _is_failing_retry(entries: tuple[LedgerEntry, ...], position: int) -> bool:
    failed = entries[position].event
    if not isinstance(failed, TickActionFailed) or not failed.names_its_object:
        return False
    return read_action_series(entries[: position + 1])[failed.acted].failures > FAILURES_BEFORE_HOLD


def holds_new_fact(entries: tuple[LedgerEntry, ...], known: int) -> bool:
    held = {entry.event.fingerprint for entry in entries[:known] if isinstance(entry.event, InboxRecorded)}
    return any(
        entry.event.fingerprint not in held
        if isinstance(entry.event, InboxRecorded)
        else not _is_failing_retry(entries, position)
        for position, entry in enumerate(entries[known:], start=known)
    )
