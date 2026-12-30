from brigade.ledger.action_series import ActionSeries
from brigade.ledger.describe_tick_action import describe_tick_action


def describe_retry(series: ActionSeries) -> str:
    return f"the retry to {describe_tick_action(series.acted)}"
