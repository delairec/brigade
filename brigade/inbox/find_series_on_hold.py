from brigade.inbox.fingerprint_action_on_hold import fingerprint_action_on_hold
from brigade.ledger.action_series import ActionSeries
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.read_action_series import read_action_series


def find_series_on_hold(entries: tuple[LedgerEntry, ...], fingerprint: str) -> ActionSeries | None:
    return next(
        (
            series
            for series in read_action_series(entries).values()
            if series.is_on_hold and fingerprint_action_on_hold(series) == fingerprint
        ),
        None,
    )
