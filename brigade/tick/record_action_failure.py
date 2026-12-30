from brigade.inbox.fingerprint_action_on_hold import ACTION_ON_HOLD_KIND, fingerprint_action_on_hold
from brigade.inbox.name_signal import name_signal
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.action_series import ActionSeries
from brigade.ledger.append_event import append_event
from brigade.ledger.format_instant import format_instant
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.runtime import Runtime
from brigade.tick.dismiss_hold_signal import dismiss_hold_signal

SHORT_ID_LENGTH = 7


def _read_series(runtime: Runtime, acted: TickAction) -> ActionSeries | None:
    return read_action_series(runtime.read_ledger(runtime.paths.state_root).entries).get(acted)


def _describe_hold(series: ActionSeries) -> NewSignal:
    fingerprint = fingerprint_action_on_hold(series)
    return NewSignal(
        kind=ACTION_ON_HOLD_KIND,
        project=series.project,
        fingerprint=fingerprint,
        evidence={
            **series.acted.to_document(),
            "error": series.error,
            "failures": series.failures,
            "first_failure": format_instant(series.first),
            "next_retry": format_instant(series.next_retry),
            "retry": f"brigade inbox retry {name_signal(fingerprint)[:SHORT_ID_LENGTH]}",
        },
    )


def record_action_failure(runtime: Runtime, failed: TickActionFailed) -> None:
    before = _read_series(runtime, failed.acted)
    append_event(runtime.paths, runtime.now, failed)
    after = _read_series(runtime, failed.acted)
    if after.is_on_hold:
        record_signal(runtime.paths, runtime.now, _describe_hold(after))
    elif before is not None:
        dismiss_hold_signal(runtime, before)
