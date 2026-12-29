from datetime import datetime

from brigade.tick.are_checks_passed import are_checks_passed
from brigade.tick.build_snapshot import ProjectFacts, TaskFacts, WaveFacts

VERIFIED_STATE = "verified"
OPEN_PULL_REQUEST = "open"
APPROVAL_REVIEW = "approval"
APPROVED_REVIEW = "approved"
PASSING_VERDICT = "pass"


def _is_verdict_accepted(task: TaskFacts, project: ProjectFacts) -> bool:
    if project.review == APPROVAL_REVIEW:
        return task.pull_request.review == APPROVED_REVIEW
    return (
        task.verdict is not None
        and task.verdict.verdict == PASSING_VERDICT
        and task.verdict.head == task.pull_request.head
    )


def is_on_merge_gate(wave: WaveFacts, task: TaskFacts, project: ProjectFacts, now: datetime) -> bool:
    return (
        wave.states.get(task.name) == VERIFIED_STATE
        and task.pull_request.state == OPEN_PULL_REQUEST
        and are_checks_passed(task.pull_request, project, now)
        and _is_verdict_accepted(task, project)
    )
