from brigade.ledger.append_event import append_event
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_passed import TickActionPassed
from brigade.runtime import Runtime
from brigade.tick.dismiss_hold_signal import dismiss_hold_signal


def record_action_pass(runtime: Runtime, acted: TickAction) -> None:
    series = read_action_series(runtime.read_ledger(runtime.paths.state_root).entries).get(acted)
    if series is None:
        return
    append_event(runtime.paths, runtime.now, TickActionPassed(**acted.to_document(), failures=series.failures))
    dismiss_hold_signal(runtime, series)
