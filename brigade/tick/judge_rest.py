from dataclasses import dataclass

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.format_instant import format_instant
from brigade.orders.is_order_due import is_order_due
from brigade.system.is_conclusion_failing import is_conclusion_failing
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import MilestoneFacts, ProjectFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.describe_holding_head import describe_holding_head
from brigade.tick.describe_retry import describe_retry
from brigade.tick.find_launch_hold import SLOTS_HOLD_PREFIX
from brigade.tick.head_proof import PENDING
from brigade.tick.is_awaiting_check_runs import is_awaiting_check_runs
from brigade.tick.is_delivered_head_accepted import is_delivered_head_accepted
from brigade.tick.is_on_merge_gate import is_on_merge_gate
from brigade.tick.is_study_due import is_study_due
from brigade.tick.last_cycle import HeldAction, LastCycle
from brigade.tick.list_held_tasks import list_held_tasks
from brigade.tick.rest import KEPT_AWAKE, NOTHING_LEFT, USER_ALONE, Rest
from brigade.tick.sleep_record import Awaited

FORGE_ACCOUNT_REASON = "forge_account"
QUOTA_REASON = "quota"
OPEN_PULL_REQUEST = "open"
PENDING_CONCLUSION = "pending"
WAITING_STATE = "queued"
PARKED_STATE = "parked"
MERGED_STATE = "merged"
AT_WORK = None


@dataclass(frozen=True)
class RestReading:
    last_cycle: LastCycle
    previous_holds: frozenset[str] = frozenset()
    disturbed: bool = False


@dataclass(frozen=True)
class _Waiting:
    snapshot: Snapshot
    projects: dict[str, ProjectFacts]
    holds: dict[object, str]
    queued: dict[tuple[str, str], str]
    retries: dict[tuple[str | None, str | None], Awaited]


def _describe_hold(held: HeldAction) -> str:
    task = getattr(held.action, "task", None)
    subject = held.action.branch if task is None else f"@TASK.{task}"
    return f"{describe_holding_head(held.held_by)}, which holds {subject} of {held.action.project}"


def _identify_held(action: object) -> tuple[str, str]:
    if hasattr(action, "task"):
        return (action.wave, action.task)
    return (action.project, action.milestone)


def _identify_retried(series: ActionSeries) -> tuple[str | None, str | None]:
    if series.acted.task is not None:
        return (series.acted.wave, series.acted.task)
    return (series.acted.project, series.acted.milestone)


def _await_retry(series: ActionSeries) -> Awaited:
    return Awaited(
        act=(
            f"{describe_retry(series)} at {format_instant(series.next_retry)}, on hold after {series.failures} failures"
        ),
        project=series.project,
    )


def _is_open(pull_request: PullRequestFacts | None) -> bool:
    return pull_request is not None and pull_request.state == OPEN_PULL_REQUEST


def _list_open_pull_requests(snapshot: Snapshot) -> tuple[tuple[str, PullRequestFacts], ...]:
    followed = [(wave.project, task.pull_request) for wave in snapshot.waves for task in wave.tasks]
    followed += [(milestone.project, milestone.pull_request) for milestone in snapshot.milestones]
    return tuple((project, pull_request) for project, pull_request in followed if _is_open(pull_request))


def _is_any_check_pending(waiting: _Waiting) -> bool:
    return any(
        is_awaiting_check_runs(pull_request, waiting.projects[project], waiting.snapshot.now)
        or any(check.conclusion == PENDING_CONCLUSION for check in pull_request.checks)
        for project, pull_request in _list_open_pull_requests(waiting.snapshot)
    )


def _is_any_run_live(snapshot: Snapshot) -> bool:
    return bool(
        snapshot.live_study_runs or snapshot.live_order_runs or any(project.live_runs for project in snapshot.projects)
    )


def _is_any_run_due(last_cycle: LastCycle) -> bool:
    snapshot = last_cycle.snapshot
    studies_on_hold = [series.acted.study for series in last_cycle.on_hold]
    orders_on_hold = [series.acted.order for series in last_cycle.on_hold]
    return any(
        study.name not in studies_on_hold and is_study_due(study, snapshot.now) for study in snapshot.studies
    ) or any(order.name not in orders_on_hold and is_order_due(order, snapshot.now) for order in snapshot.orders)


def _is_forge_account_lost(wave: WaveFacts) -> bool:
    return wave.forge_account_unavailable or (wave.pause is not None and wave.pause.reason == FORGE_ACCOUNT_REASON)


def _is_kept_awake(reading: RestReading, holds: tuple[str, ...], waiting: _Waiting) -> bool:
    snapshot = reading.last_cycle.snapshot
    held_actions = [held.action for held in reading.last_cycle.held]
    return (
        reading.disturbed
        or not reading.previous_holds.issuperset(holds)
        or any(held.held_by.proof.state == PENDING for held in reading.last_cycle.held)
        or any(action not in held_actions for action in reading.last_cycle.actions)
        or _is_any_run_live(snapshot)
        or _is_any_run_due(reading.last_cycle)
        or _is_any_check_pending(waiting)
        or any(_is_forge_account_lost(wave) for wave in snapshot.waves)
    )


def _await_merge(project: str, pull_request: PullRequestFacts) -> Awaited:
    return Awaited(
        act=f"the merge of pull request {pull_request.number} of {project}",
        project=project,
        pull_request=pull_request.number,
    )


def _find_merge(wave: WaveFacts, task: TaskFacts, waiting: _Waiting) -> Awaited | None:
    if task.pull_request is None:
        is_merge_named = task.merge_command is not None and is_delivered_head_accepted(wave, task)
        return Awaited(act=task.merge_command, project=wave.project) if is_merge_named else AT_WORK
    is_ready = not task.pull_request.behind and is_on_merge_gate(
        wave, task, waiting.projects[wave.project], waiting.snapshot.now
    )
    return _await_merge(wave.project, task.pull_request) if is_ready else AT_WORK


def _find_queued_act(wave: WaveFacts, task: TaskFacts, waiting: _Waiting) -> Awaited | None:
    cause = waiting.queued[(wave.wave, task.name)]
    if cause.startswith(SLOTS_HOLD_PREFIX):
        return AT_WORK
    return Awaited(act=f"@TASK.{task.name} of {wave.wave} is queued: {cause}", project=wave.project)


def _find_task_act(wave: WaveFacts, task: TaskFacts, waiting: _Waiting) -> Awaited | None:
    hold = waiting.holds.get((wave.wave, task.name))
    if hold is not None:
        return Awaited(act=hold, project=wave.project)
    retry = waiting.retries.get((wave.wave, task.name))
    if retry is not None:
        return retry
    state = wave.states.get(task.name, WAITING_STATE)
    if state == PARKED_STATE:
        return Awaited(act=f"brigade wave requeue {wave.wave} {task.name}", project=wave.project)
    if state == WAITING_STATE:
        return _find_queued_act(wave, task, waiting)
    return _find_merge(wave, task, waiting)


def _describe_resume(wave: WaveFacts) -> Awaited:
    if wave.pause.reason == QUOTA_REASON:
        return Awaited(
            act=f"the wave {wave.wave} resumes at {format_instant(wave.pause.resume_at)}", project=wave.project
        )
    return Awaited(act=f"brigade wave resume {wave.wave}", project=wave.project)


def _list_wave_acts(wave: WaveFacts, waiting: _Waiting) -> tuple[Awaited | None, ...]:
    if wave.pause is None:
        unmerged = [task for task in wave.tasks if wave.states.get(task.name) != MERGED_STATE]
        return tuple(_find_task_act(wave, task, waiting) for task in unmerged)
    merges = [_find_merge(wave, task, waiting) for task in wave.tasks]
    return (_describe_resume(wave), *(merge for merge in merges if merge is not None))


def _is_any_check_failing(pull_request: PullRequestFacts) -> bool:
    return any(is_conclusion_failing(check.conclusion) for check in pull_request.checks)


def _find_milestone_act(milestone: MilestoneFacts, waiting: _Waiting) -> Awaited | None:
    hold = waiting.holds.get((milestone.project, milestone.milestone))
    if hold is not None:
        return Awaited(act=hold, project=milestone.project)
    if milestone.blocked_rebase is not None:
        question = milestone.blocked_rebase.question
        return Awaited(
            act=f"an answer on the rebase of {milestone.branch}: {question}",
            project=milestone.project,
        )
    retry = waiting.retries.get((milestone.project, milestone.milestone))
    if retry is not None:
        return retry
    if milestone.behind_main or _is_any_check_failing(milestone.pull_request):
        return AT_WORK
    return _await_merge(milestone.project, milestone.pull_request)


def judge_rest(reading: RestReading) -> Rest:
    snapshot = reading.last_cycle.snapshot
    holds = tuple(_describe_hold(held) for held in reading.last_cycle.held)
    retries = {_identify_retried(series): _await_retry(series) for series in reading.last_cycle.on_hold}
    held_tasks = list_held_tasks(snapshot, reading.last_cycle.actions)
    waiting = _Waiting(
        snapshot=snapshot,
        projects={project.name: project for project in snapshot.projects},
        holds={_identify_held(held.action): _describe_hold(held) for held in reading.last_cycle.held},
        queued={(held.wave, held.task): held.cause for held in held_tasks},
        retries=retries,
    )
    if _is_kept_awake(reading, holds, waiting):
        return Rest(state=KEPT_AWAKE, holds=holds)
    delivered = [milestone for milestone in snapshot.milestones if _is_open(milestone.pull_request)]
    acts = [act for wave in snapshot.waves for act in _list_wave_acts(wave, waiting)]
    acts += [_find_milestone_act(milestone, waiting) for milestone in delivered]
    if AT_WORK in acts:
        return Rest(state=KEPT_AWAKE, holds=holds)
    acts += [retry for retry in map(_await_retry, reading.last_cycle.on_hold) if retry not in acts]
    merges = [
        Awaited(act=milestone.merge_command, project=milestone.project)
        for milestone in snapshot.milestones
        if milestone.merge_command is not None
    ]
    state = USER_ALONE if snapshot.waves or delivered else NOTHING_LEFT
    return Rest(state=state, awaits=(*acts, *merges), holds=holds)
