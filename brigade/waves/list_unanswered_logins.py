from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.is_forge_account_unavailable import is_forge_account_unavailable
from brigade.waves.unanswered_login import NOT_GIVEN, UnansweredLogin


def list_unanswered_logins(entries: tuple[LedgerEntry, ...], record: ForgeAccountRecord) -> tuple[UnansweredLogin, ...]:
    if record.unanswered or not is_forge_account_unavailable(entries, record):
        return record.unanswered
    logins = [entry.event.login for entry in entries if isinstance(entry.event, ForgeAccountUnavailable)]
    return (UnansweredLogin(login=logins[-1], finding=NOT_GIVEN),)
