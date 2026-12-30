import json
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta
from pathlib import Path

from brigade.git.add_detached_worktree import DetachedWorktree, add_detached_worktree
from brigade.git.remove_detached_worktree import remove_detached_worktree
from brigade.ledger.append_event import append_event
from brigade.ledger.run_profiled import RunProfiled
from brigade.ledger.signal_recorded import SignalRecorded
from brigade.runs.ask_progress import ask_progress
from brigade.runs.describe_finished import describe_finished
from brigade.runs.describe_profile import ProfiledSegment, describe_profile
from brigade.runs.plan_run import RunPlan
from brigade.runs.run_locations import RESULT_FILE, SEGMENTS_DIRECTORY
from brigade.runs.run_segment import TURN_LIMIT, WALL_LIMIT_OUTCOME, SegmentRecord, run_segment
from brigade.runtime import Runtime
from brigade.system.hold_lock import hold_lock
from brigade.system.locate_worktrees_lock import locate_worktrees_lock
from brigade.system.stop_signal_receiver import StopSignalReceiver
from brigade.system.write_json_atomically import write_json_atomically

RUN_REASON = "brigade run"

BUDGET_REACHED = "budget_reached"
WALL_LIMIT_REACHED = "wall_limit_reached"
SOFT_LIMIT_OUTCOME = "soft_limit"
CLOCK_OUTCOMES = (WALL_LIMIT_OUTCOME, SOFT_LIMIT_OUTCOME)
BUDGET_EXCEEDED = "budget_exceeded"
RELAUNCH_SIGNALS = {
    TURN_LIMIT: BUDGET_REACHED,
    WALL_LIMIT_OUTCOME: WALL_LIMIT_REACHED,
    SOFT_LIMIT_OUTCOME: WALL_LIMIT_REACHED,
    "handed_over": "handed_over",
    "undeclared": "undeclared",
}


def _ends_on_the_clock(record: SegmentRecord) -> bool:
    return record.outcome in CLOCK_OUTCOMES


def _holds_progress(plan: RunPlan, runtime: Runtime) -> bool:
    return ask_progress(plan, "detect_entry", runtime).holds_entry


def _describe_signal(plan: RunPlan, record: SegmentRecord) -> SignalRecorded:
    ended_on_the_clock = _ends_on_the_clock(record)
    return SignalRecorded(
        signal=RELAUNCH_SIGNALS[record.outcome],
        project=plan.project,
        procedure=plan.procedure.name,
        run=plan.run_id,
        segment=record.number,
        budget=plan.budget.applied,
        wall_limit_s=plan.wall_limit_s if ended_on_the_clock else None,
    )


def _describe_budget_exceeded(plan: RunPlan, record: SegmentRecord, turns: int) -> SignalRecorded:
    return SignalRecorded(
        signal=BUDGET_EXCEEDED,
        project=plan.project,
        procedure=plan.procedure.name,
        run=plan.run_id,
        segment=record.number,
        budget=plan.budget.applied,
        turns=turns,
    )


def _locate_segment_result(plan: RunPlan, number: int) -> Path:
    return plan.run_directory / SEGMENTS_DIRECTORY / str(number) / RESULT_FILE


def _describe_profile(plan: RunPlan, record: SegmentRecord, finished_at: datetime, runtime: Runtime) -> RunProfiled:
    segment = ProfiledSegment(
        run_directory=plan.run_directory,
        segment=record.number,
        finished_at=finished_at,
        client=plan.client,
        worktree=str(plan.worktree),
        cost_usd=record.cost_usd,
    )
    return describe_profile(segment, plan.client_adapter, plan.configuration, runtime)


def _run_with_handovers(
    plan: RunPlan, runtime: Runtime, stop: StopSignalReceiver, return_to_client: Callable[[RunPlan], RunPlan]
) -> list[SegmentRecord]:
    records = []
    instant = runtime.now
    if plan.budget_applied is not None:
        append_event(runtime.paths, instant, plan.budget_applied)
    if plan.client_switched is not None:
        append_event(runtime.paths, instant, plan.client_switched)
    while True:
        record = run_segment(plan, records[-1].number + 1 if records else plan.first_segment, runtime, stop)
        records.append(record)
        instant += timedelta(milliseconds=record.measured_ms)
        finished = describe_finished(plan, record)
        append_event(runtime.paths, instant, _describe_profile(plan, record, instant, runtime))
        write_json_atomically(
            _locate_segment_result(plan, record.number), append_event(runtime.paths, instant, finished)
        )
        if finished.main_turns is not None and finished.main_turns > plan.budget.applied:
            append_event(runtime.paths, instant, _describe_budget_exceeded(plan, record, finished.main_turns))
        if record.outcome not in RELAUNCH_SIGNALS:
            return records
        append_event(runtime.paths, instant, _describe_signal(plan, record))
        if len(records) > plan.handovers or not _holds_progress(plan, runtime):
            return records
        returned = return_to_client(plan)
        if returned is not plan:
            append_event(runtime.paths, instant, returned.client_switched)
            plan = returned


def _describe_disposable_worktree(plan: RunPlan) -> DetachedWorktree:
    return DetachedWorktree(repository=plan.cwd, path=plan.worktree, start="HEAD", reason=RUN_REASON)


def _hold_worktrees_lock(plan: RunPlan, runtime: Runtime) -> AbstractContextManager:
    if plan.project is None:
        return nullcontext()
    return hold_lock(locate_worktrees_lock(runtime.paths.lock_directory, plan.project))


def _keep_the_plan(plan: RunPlan) -> RunPlan:
    return plan


def run_segments(
    plan: RunPlan,
    runtime: Runtime,
    stop: StopSignalReceiver,
    return_to_client: Callable[[RunPlan], RunPlan] = _keep_the_plan,
) -> list[SegmentRecord]:
    if plan.disposable_worktree:
        with _hold_worktrees_lock(plan, runtime):
            add_detached_worktree(runtime.run_process, _describe_disposable_worktree(plan))
    try:
        records = _run_with_handovers(plan, runtime, stop, return_to_client)
    finally:
        if plan.disposable_worktree:
            with _hold_worktrees_lock(plan, runtime):
                remove_detached_worktree(runtime.run_process, _describe_disposable_worktree(plan))
    last_result = _locate_segment_result(plan, records[-1].number)
    write_json_atomically(plan.run_directory / RESULT_FILE, json.loads(last_result.read_text(encoding="utf-8")))
    return records
