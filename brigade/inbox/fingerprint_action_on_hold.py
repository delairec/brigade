from brigade.ledger.action_series import ActionSeries
from brigade.ledger.format_instant import format_instant

ACTION_ON_HOLD_KIND = "action_on_hold"
SEPARATOR = ":"


def fingerprint_action_on_hold(series: ActionSeries) -> str:
    action, *names = series.acted.to_document().items()
    acted_on = [f"{name}={value}" for name, value in names if value is not None]
    return SEPARATOR.join([ACTION_ON_HOLD_KIND, action[1], *acted_on, format_instant(series.first)])
