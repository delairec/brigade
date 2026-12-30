from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.fingerprint_action_on_hold import fingerprint_action_on_hold
from brigade.inbox.read_inbox import NEW_STATUS, read_inbox
from brigade.ledger.action_series import ActionSeries
from brigade.runtime import Runtime


def dismiss_hold_signal(runtime: Runtime, series: ActionSeries) -> None:
    fingerprint = fingerprint_action_on_hold(series)
    for signal in read_inbox(runtime.paths.state_root, runtime.now):
        if signal.fingerprint == fingerprint and signal.status == NEW_STATUS:
            dismiss_signal(runtime.paths, runtime.now, signal)
