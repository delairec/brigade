from datetime import timedelta

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.format_instant import format_instant
from brigade.tick.build_snapshot import SETTLED_STATES, Snapshot, TaskFacts, WaveFacts
from brigade.tick.describe_retry import describe_retry
from brigade.tick.is_paused_on_the_quota import is_paused_on_the_quota
from brigade.tick.sleep_record import DueInstant


def _list_resumes(snapshot: Snapshot) -> tuple[DueInstant, ...]:
    return tuple(
        DueInstant(what=f"the wave {wave.wave} resumes", at=format_instant(wave.pause.resume_at))
        for wave in snapshot.waves
        if wave.pause is not None and wave.pause.resume_at is not None
    )


def _is_stall_awaited(wave: WaveFacts, task: TaskFacts, signalled: frozenset[str]) -> bool:
    return (
        task.last_action is not None
        and wave.states.get(task.name) not in SETTLED_STATES
        and not is_paused_on_the_quota(wave, task)
        and f"stall:{wave.project}:{wave.wave}:{task.name}" not in signalled
    )


def list_due_instants(
    snapshot: Snapshot, signalled: frozenset[str], on_hold: tuple[ActionSeries, ...]
) -> tuple[DueInstant, ...]:
    retries = tuple(DueInstant(what=describe_retry(series), at=format_instant(series.next_retry)) for series in on_hold)
    retried_tasks = frozenset((series.acted.wave, series.acted.task) for series in on_hold)
    delay = timedelta(minutes=snapshot.stall_after)
    stalls = tuple(
        DueInstant(what=f"@TASK.{task.name} of {wave.wave} stalls", at=format_instant(task.last_action + delay))
        for wave in snapshot.waves
        for task in wave.tasks
        if (wave.wave, task.name) not in retried_tasks
        and _is_stall_awaited(wave, task, signalled)
        and task.last_action + delay > snapshot.now
    )
    return _list_resumes(snapshot) + retries + stalls
