from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.read_inbox import NEW_STATUS, Signal, read_inbox
from brigade.orders.park_order import SIGNAL_KIND
from brigade.runtime import Runtime


def _tells_a_refused_recipe(signal: Signal, order: str) -> bool:
    if signal.kind != SIGNAL_KIND or signal.status != NEW_STATUS:
        return False
    return signal.evidence["order"] == order and signal.evidence["run"] is None


def dismiss_recipe_signals(runtime: Runtime, order: str) -> None:
    for signal in read_inbox(runtime.paths.state_root, runtime.now):
        if _tells_a_refused_recipe(signal, order):
            dismiss_signal(runtime.paths, runtime.now, signal)
