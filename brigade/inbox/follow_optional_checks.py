from datetime import datetime

from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.inbox.settle_signal import settle_signal
from brigade.runtime import Runtime

SIGNAL_KIND = "optional_check"
SUCCEEDED = "success"


def _read_completion(check_run: ObservedCheckRun, runtime: Runtime) -> datetime:
    return runtime.now if check_run.completed_at is None else datetime.fromisoformat(check_run.completed_at)


def _is_new_failure(signal: Signal | None, completion: datetime) -> bool:
    if signal is None:
        return True
    return signal.settled_at is not None and datetime.fromisoformat(signal.settled_at) < completion


def _record_failure(runtime: Runtime, project: str, fingerprint: str, failure: ObservedCheckRun) -> None:
    evidence = {
        "check": failure.name,
        "conclusion": failure.conclusion,
        "pull_request": failure.pull_request,
        "branch": failure.branch,
        "head": failure.head,
    }
    record_signal(
        runtime.paths,
        runtime.now,
        NewSignal(kind=SIGNAL_KIND, project=project, fingerprint=fingerprint, evidence=evidence),
    )


def follow_optional_checks(
    runtime: Runtime, project: str, observed: tuple[ObservedCheckRun, ...], failures: tuple[ObservedCheckRun, ...]
) -> None:
    concluded = [check_run for check_run in observed if check_run.conclusion == SUCCEEDED] + list(failures)
    last_runs = {
        check_run.name: check_run
        for check_run in sorted(concluded, key=lambda check_run: _read_completion(check_run, runtime))
    }
    signals = {signal.fingerprint: signal for signal in read_inbox(runtime.paths.state_root, runtime.now)}
    for name, last_run in last_runs.items():
        fingerprint = f"{SIGNAL_KIND}:{project}:{name}"
        signal = signals.get(fingerprint)
        if last_run.conclusion == SUCCEEDED:
            if signal is not None and signal.settled_at is None:
                settle_signal(runtime.paths, runtime.now, signal)
        elif _is_new_failure(signal, _read_completion(last_run, runtime)):
            _record_failure(runtime, project, fingerprint, last_run)
