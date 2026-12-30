from brigade.ledger.action_series import ActionSeries
from brigade.ledger.read_action_series import read_action_series
from brigade.runtime import Runtime


def list_actions_on_hold(runtime: Runtime) -> tuple[ActionSeries, ...]:
    series = read_action_series(runtime.read_ledger(runtime.paths.state_root).entries)
    return tuple(counted for counted in series.values() if counted.holds_back(runtime.now))
