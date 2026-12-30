from brigade.ledger.append_event import append_event
from brigade.ledger.tick_action_unplanned import TickActionUnplanned
from brigade.runtime import Runtime
from brigade.tick.dismiss_hold_signal import dismiss_hold_signal
from brigade.tick.list_unplanned_actions import TickPlan, list_unplanned_actions


def drop_unplanned_actions(runtime: Runtime, plan: TickPlan) -> None:
    for series in list_unplanned_actions(runtime, plan):
        dropped = TickActionUnplanned(**series.acted.to_document(), failures=series.failures)
        append_event(runtime.paths, runtime.now, dropped)
        dismiss_hold_signal(runtime, series)
