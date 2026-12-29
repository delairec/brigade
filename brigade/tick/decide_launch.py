from brigade.ledger.task_state import HANDOVER_RESUME_REASON
from brigade.tick.actions import LaunchTask, ResumeTaskRun
from brigade.tick.build_snapshot import TaskFacts, WaveFacts
from brigade.tick.head_proof import ForgeCheck, HeadChecks

RUNNING_STATE = "running"
OPEN_PULL_REQUEST = "open"


def _read_open_pull_request_checks(task: TaskFacts) -> HeadChecks | None:
    if task.pull_request is None or task.pull_request.state != OPEN_PULL_REQUEST:
        return None
    return HeadChecks(
        head=task.pull_request.head,
        checks=tuple(ForgeCheck(name=check.name, conclusion=check.conclusion) for check in task.pull_request.checks),
    )


def decide_launch(wave: WaveFacts, task: TaskFacts) -> LaunchTask | ResumeTaskRun:
    if task.handed_over_run is not None:
        return ResumeTaskRun(
            wave=wave.wave,
            task=task.name,
            run=task.handed_over_run.run,
            state=RUNNING_STATE,
            reason=HANDOVER_RESUME_REASON,
            slot=task.handed_over_run.slot,
        )
    return LaunchTask(
        project=wave.project,
        wave=wave.wave,
        branch=wave.base,
        task=task.name,
        task_branch=task.branch,
        pull_request_checks=_read_open_pull_request_checks(task),
    )
