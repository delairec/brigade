from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.inbox.read_inbox import read_inbox
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.inbox.settle_signal import settle_signal
from brigade.runtime import Runtime

SIGNAL_KIND = "missing_check"


def _describe_missing_check(project: str, missing: NeverStartedCheck) -> NewSignal:
    reason = (
        f"the required check {missing.check} never started on {missing.place}: correct the setting that requires it on"
        " the forge, or the workflow that should run it"
    )
    return NewSignal(
        kind=SIGNAL_KIND,
        project=project,
        fingerprint=f"{SIGNAL_KIND}:{project}:{missing.check}",
        evidence={"check": missing.check, "place": missing.place, "reason": reason},
    )


def follow_missing_checks(runtime: Runtime, project: str, never_started: tuple[NeverStartedCheck, ...]) -> None:
    unsettled = {
        signal.fingerprint: signal
        for signal in read_inbox(runtime.paths.state_root, runtime.now)
        if signal.kind == SIGNAL_KIND and signal.project == project and signal.settled_at is None
    }
    missing = {check.check: _describe_missing_check(project, check) for check in reversed(never_started)}
    blocking = {signal.fingerprint for signal in missing.values()}
    for signal in reversed(missing.values()):
        if signal.fingerprint not in unsettled:
            record_signal(runtime.paths, runtime.now, signal)
    for fingerprint, signal in unsettled.items():
        if fingerprint not in blocking:
            settle_signal(runtime.paths, runtime.now, signal)
