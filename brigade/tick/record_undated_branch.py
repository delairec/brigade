from brigade.inbox.fingerprint_undated_branch import UNDATED_BRANCH_KIND, fingerprint_undated_branch
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.runtime import Runtime
from brigade.tick.actions import SignalUndatedBranch

KEEPING_REASON = (
    "git no longer holds the date of its last move, so brigade cannot tell that it has not moved for seven days"
)


def record_undated_branch(runtime: Runtime, action: SignalUndatedBranch) -> None:
    record_signal(
        runtime.paths,
        runtime.now,
        NewSignal(
            kind=UNDATED_BRANCH_KIND,
            project=action.project,
            fingerprint=fingerprint_undated_branch(action.project, action.branch, action.head),
            evidence={
                "project": action.project,
                "branch": action.branch,
                "head": action.head,
                "reason": KEEPING_REASON,
            },
        ),
    )
