import argparse
import dataclasses
import functools
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

from brigade.collecting.collect_document import CollectionRequest, collect_document
from brigade.collecting.collector_environment import CollectorInputs
from brigade.collecting.collector_equipment import CollectorEquipment
from brigade.collecting.read_local_branches import LocalBranches, read_local_branches
from brigade.command import Argument, Command, ExclusiveArguments
from brigade.commands._equip_collector import equip_collector
from brigade.commands._equip_preflight import equip_preflight
from brigade.commands._equip_project_forge import equip_project_forge
from brigade.commands._equip_recipe_resolvers import equip_recipe_resolvers
from brigade.commands._equip_registered_collector import equip_registered_collector
from brigade.commands._keep_check_readings import keep_check_readings
from brigade.commands._launch_branch_rebase import launch_branch_rebase
from brigade.commands._list_branch_check_runs import list_branch_check_runs
from brigade.commands._read_cli_login import read_cli_login
from brigade.commands._read_forge_environment import FORGE_KIND, ForgeSlot, read_forge_environment
from brigade.commands._remember_forge_logins import remember_forge_logins
from brigade.commands._repair_red_head import repair_red_head
from brigade.commands._resolve_order import resolve_order
from brigade.commands._silence_forge_logins import silence_forge_logins
from brigade.commands.run_start import run
from brigade.corpus.prepare_project_tree import prepare_project_tree
from brigade.corpus.read_entities import Entity
from brigade.corpus.read_entity import read_entity
from brigade.errors import StandingDown, UsageError
from brigade.forge_checks.count_followed_checks import count_followed_checks
from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.git.add_branch_worktree import BranchWorktree
from brigade.git.add_worktree_on_branch import add_worktree_on_branch
from brigade.git.list_local_branches import list_local_branches
from brigade.git.merge_task_branch import TaskBranchMerge, merge_task_branch
from brigade.inbox.record_check_runs import CheckRunsRecording, record_check_runs
from brigade.ledger.append_event import append_event
from brigade.ledger.branch_base_gone import BranchBaseGone
from brigade.ledger.describe_tick_action import describe_tick_action
from brigade.ledger.format_instant import format_instant
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_pr_described import MilestonePrDescribed
from brigade.ledger.milestone_reported import MilestoneReported
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.pr_merged import PrMerged
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.task_parked import TaskParked
from brigade.ledger.task_preflighted import TaskPreflighted
from brigade.ledger.task_rebased import TaskRebased
from brigade.ledger.task_reported import TaskReported
from brigade.ledger.task_state import TaskState
from brigade.ledger.task_verdict import TaskVerdict
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_resumed import WaveResumed
from brigade.orders.convert_order import Order
from brigade.orders.detach_order_run import detach_order_run
from brigade.orders.dismiss_recipe_signals import dismiss_recipe_signals
from brigade.orders.park_order import park_order
from brigade.orders.read_order import read_order
from brigade.orders.start_order_run import start_order_run
from brigade.orders.stop_order_run import stop_order_run
from brigade.preflights.read_preflight_file import read_preflight_file
from brigade.preflights.run_preflight import BUILT_IN_PREFLIGHTS, PreflightOutcome, PreflightRun, run_preflight
from brigade.recipes.find_recipe_refusal import find_recipe_refusal
from brigade.recipes.require_playable_recipe import require_playable_recipe
from brigade.registry.find_project import find_project
from brigade.registry.find_project_at import find_project_at
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.registry.read_project_field import read_project_field
from brigade.registry.read_project_forge import NO_FORGE, read_project_forge
from brigade.registry.read_projects import read_projects
from brigade.runs.create_run_id import create_run_id
from brigade.runs.is_recorded_process_alive import is_recorded_process_alive
from brigade.runs.is_run_live_on import is_run_live_on
from brigade.runs.read_run_document import read_run_document
from brigade.runs.run_locations import RUN_RECORD_FILE, RUNS_DIRECTORY
from brigade.runs.run_record import RUN_RECORD_SHAPE, RunRecord
from brigade.runtime import Runtime
from brigade.studies.describe_milestone_report import describe_milestone_report
from brigade.studies.describe_study_order import describe_study_order
from brigade.studies.describe_task_report import describe_task_report
from brigade.studies.read_study import Study, read_study
from brigade.studies.read_study_recipe import read_study_recipe
from brigade.system.ask_check_logs import CheckLogsQuery, ask_check_logs
from brigade.system.ask_forge_account import ask_forge_account
from brigade.system.ask_pull_request import PullRequestQuery, ask_pull_request
from brigade.system.collector_places import locate_collectors
from brigade.system.hold_lock import hold_lock
from brigade.system.hold_lock_without_waiting import hold_lock_without_waiting
from brigade.system.instant_formats import COMPACT_INSTANT_FORMAT
from brigade.system.locate_worktrees_lock import locate_worktrees_lock
from brigade.system.parse_configuration import Configuration
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.system.read_configuration import CONFIGURATION_OPTIONAL, read_configuration
from brigade.system.remove_expired_trails import remove_expired_trails
from brigade.system.repeat_until_signalled import repeat_until_signalled
from brigade.system.run_reporting_failure import run_reporting_failure
from brigade.system.trail_locations import TICKS_DIRECTORY, TRAIL_SUFFIX
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.actions import (
    CarryOpenedPullRequest,
    CloseMilestone,
    CloseWave,
    CollectCheckRuns,
    CollectReviewThreads,
    CutMilestoneBranch,
    DescribeMilestonePullRequest,
    FollowCheckRuns,
    KeepBranch,
    LaunchCheckRepair,
    LaunchOrder,
    LaunchRemediation,
    LaunchStudy,
    LaunchTask,
    LaunchVerification,
    MergePullRequest,
    MergeTaskBranch,
    NameMergeCommand,
    OpenMergeWorktree,
    ParkOrder,
    ParkTask,
    PauseWave,
    ProfileKeptSegment,
    RebaseMilestone,
    RebaseTask,
    RebuildTask,
    RecordGoneBase,
    RecordTaskState,
    RemoveIntegrationBranch,
    RemoveLeftover,
    RemoveTaskWorktree,
    ReportMilestone,
    ReportTask,
    ResumeTaskRun,
    ResumeWave,
    RunPreflight,
    SignalStall,
    SignalUndatedBranch,
    StartWave,
    StopOrderRun,
)
from brigade.tick.apply_actions import apply_actions
from brigade.tick.build_snapshot import ForgeReaders, Snapshot, build_snapshot
from brigade.tick.decide import decide
from brigade.tick.describe_holding_head import describe_holding_head
from brigade.tick.drop_unplanned_actions import drop_unplanned_actions
from brigade.tick.end_full_tick import TickEnding, end_full_tick
from brigade.tick.find_holding_head import find_holding_head
from brigade.tick.find_wave_start_hold import find_wave_start_hold
from brigade.tick.follow_check_runs import follow_check_runs
from brigade.tick.head_proof import HoldingHead
from brigade.tick.heartbeat import Heartbeat
from brigade.tick.hold_launches import hold_launches
from brigade.tick.identify_action import identify_action
from brigade.tick.last_cycle import LastCycle
from brigade.tick.ledger_reading_keeper import LedgerReadingKeeper
from brigade.tick.list_actions_on_hold import list_actions_on_hold
from brigade.tick.list_held_tasks import list_held_tasks
from brigade.tick.list_never_started_checks import list_never_started_checks
from brigade.tick.list_unplanned_actions import TickPlan, list_unplanned_actions
from brigade.tick.open_full_tick import open_full_tick
from brigade.tick.pause_wave import pause_wave
from brigade.tick.plan_check_runs_following import plan_check_runs_following
from brigade.tick.plan_connectors import plan_connectors
from brigade.tick.plan_kept_profiles import plan_kept_profiles
from brigade.tick.plan_launches import HeldTask
from brigade.tick.prepare_task_worktree import prepare_task_worktree
from brigade.tick.profile_kept_segment import BoundClients, profile_kept_segment
from brigade.tick.read_ruled_task import read_ruled_task
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.rebase_task import rebase_task
from brigade.tick.record_action_failure import record_action_failure
from brigade.tick.record_action_pass import record_action_pass
from brigade.tick.record_kept_branch import record_kept_branch
from brigade.tick.record_review_threads import record_review_threads
from brigade.tick.record_stall import record_stall
from brigade.tick.record_undated_branch import record_undated_branch
from brigade.tick.redirect_tick_output import redirect_tick_output
from brigade.tick.remove_integration_branch import remove_integration_branch
from brigade.tick.remove_leftover import remove_leftover
from brigade.tick.remove_task_worktree import remove_task_worktree
from brigade.tick.run_cycles import Cycles, CyclesOutcome, run_cycles
from brigade.tick.settle_forge_account import ForgeAccountDemand, SettledForgeAccount, settle_forge_account
from brigade.tick.settle_registered_tools import settle_registered_tools
from brigade.tick.start_full_tick import ForgeAccess, start_full_tick
from brigade.tick.tasks_not_launched import TasksNotLaunched
from brigade.tick.tick_forge import TickForge
from brigade.tick.watch_for_work import watch_for_work
from brigade.tick.write_build_brief import write_build_brief
from brigade.tick.write_rebuild_brief import write_rebuild_brief
from brigade.tick.write_repair_brief import write_repair_brief
from brigade.triage.deliver_patterns import WaveDelivery, deliver_patterns
from brigade.verify.preflight_pull_request import PreflightDemand, preflight_pull_request
from brigade.verify.preflight_task_branch import BranchPreflightDemand, preflight_task_branch
from brigade.verify.record_verdict import REVIEW_SLOT
from brigade.waves.compose_milestone_title import MilestoneTitleDemand, compose_milestone_title
from brigade.waves.cut_milestone_branch import MilestoneBranchDemand, cut_milestone_branch
from brigade.waves.describe_wave_halt import describe_wave_halt
from brigade.waves.list_unanswered_logins import list_unanswered_logins
from brigade.waves.locate_branch_worktree import locate_branch_worktree
from brigade.waves.locate_forge_branch import locate_forge_branch
from brigade.waves.locate_project_main import locate_project_main
from brigade.waves.pull_request_titles import PullRequestTitles
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.rebase_milestone_branches import MilestoneBranchesRebase, rebase_milestone_branches
from brigade.waves.start_preflighted_wave import PreflightedWaveStart, start_preflighted_wave
from brigade.waves.start_project_wave import WaveStart, start_project_wave
from brigade.waves.unanswered_login import UnansweredLogin

DOCUMENT_SCHEMA_VERSION = 1
BUILD_PROCEDURE = "build-task"
BUILD_SLOT = "build"
TASK_TYPE = "TASK"
MILESTONE_TYPE = "MILESTONE"
REVIEW_PROCEDURE = "review-pr"
REMEDIATE_PROCEDURE = "remediate-pr"
REMEDIATE_SLOT = "remediate"
REBASE_PROCEDURE = "rebase-on-base"
REBASE_SLOT = "rebase"
PR_OPEN_STATE = "pr_open"
FIXING_STATE = "fixing"
CHECK_LOG_LINES = 200
RUNNING_STATE = "running"
VERIFYING_STATE = "verifying"
MERGED_STATE = "merged"
PATH_FIELD = "PATH"
WAVE_PREFLIGHT = "wave"
NO_PREFLIGHT_PARAMETERS = {}
NO_LOGIN = None
NO_PULL_REQUEST_OFF_A_FORGE = None
NO_PULL_REQUEST_FOUND = None
NO_NEVER_STARTED_CHECK = ()
FAILED_RESULT = "fail"
TICK_INTERVAL_S = 300
CYCLE_CAP = 10
LOCK_NAME = "tick.lock"
COMMAND_NAME = "tick"
CLI_KEY = "cli"
CLIENT_KIND = "client"
COLLECTOR_KIND = "collector"
CHECK_RUNS_COLLECTOR = "check-runs"
REVIEW_THREADS_COLLECTOR = "pr-threads"
BEGINNING = date(1970, 1, 1)
NO_PARAMETERS = {}
NO_REFRESH = False
NO_PROJECT_SILENCED = frozenset()
NOT_HELD = None


def _locate_heartbeat(runtime: Runtime):
    return runtime.paths.heartbeat_file


def _locate_lock(runtime: Runtime):
    return runtime.paths.lock_directory / LOCK_NAME


def _locate_trail(runtime: Runtime):
    return runtime.paths.state_root / TICKS_DIRECTORY / f"{runtime.now.strftime(COMPACT_INSTANT_FORMAT)}{TRAIL_SUFFIX}"


def _launch_rebase_of_the_branch(runtime: Runtime, configuration: Configuration, action: LaunchTask, worktree: Path):
    rebasing = argparse.Namespace(
        procedure=configuration.procedures.get(REBASE_SLOT, REBASE_PROCEDURE),
        slot=REBASE_SLOT,
        project=action.project,
        cwd=str(worktree),
        brief=None,
        arguments=(f"task=@TASK.{action.task}", f"base={action.branch}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    append_event(runtime.paths, runtime.now, TaskState(wave=action.wave, task=action.task, state=RUNNING_STATE))
    run(rebasing, runtime)


def _equip_tick_forge(runtime: Runtime, configuration: Configuration, project_name: str) -> TickForge:
    project = find_project(read_projects(runtime), project_name)
    return TickForge(
        read_environment=_cache_forge_environment(runtime, configuration, read_project_forge(project)),
        list_check_runs=list_branch_check_runs(runtime, configuration, project),
    )


def _launch_task(runtime: Runtime, configuration: Configuration, action: LaunchTask) -> HoldingHead | None:
    forge = _equip_tick_forge(runtime, configuration, action.project)
    prepared = prepare_task_worktree(runtime, configuration, action, forge)
    if prepared.conflicted:
        _launch_rebase_of_the_branch(runtime, configuration, action, prepared.worktree.path)
        return NOT_HELD
    if prepared.held_by is not None:
        sys.stderr.write(f"brigade tick: @TASK.{action.task} waits: {describe_holding_head(prepared.held_by)}\n")
        repair_red_head(runtime, configuration, find_project(read_projects(runtime), action.project), prepared.held_by)
        return prepared.held_by
    worktree = prepared.worktree
    ruled_task = read_ruled_task(runtime, configuration, action, prepared)
    building = argparse.Namespace(
        procedure=configuration.procedures.get(BUILD_SLOT, BUILD_PROCEDURE),
        slot=BUILD_SLOT,
        project=action.project,
        cwd=str(worktree.path),
        brief=str(write_build_brief(runtime.paths.state_root, action, prepared, ruled_task)),
        arguments=(f"task=@TASK.{action.task}", f"base={action.branch}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    append_event(runtime.paths, runtime.now, TaskState(wave=action.wave, task=action.task, state=RUNNING_STATE))
    run(building, runtime)
    return NOT_HELD


def _name_verified(action: LaunchVerification) -> tuple[str, ...]:
    if action.pr is None:
        return (f"task=@TASK.{action.task}",)
    return (f"pr={action.pr}", f"task=@TASK.{action.task}")


def _launch_verification(runtime: Runtime, configuration: Configuration, action: LaunchVerification) -> None:
    verifying = argparse.Namespace(
        procedure=configuration.procedures.get(REVIEW_SLOT, REVIEW_PROCEDURE),
        slot=REVIEW_SLOT,
        project=action.project,
        cwd=action.worktree,
        brief=None,
        arguments=_name_verified(action),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    run(verifying, runtime)


def _launch_remediation(runtime: Runtime, configuration: Configuration, action: LaunchRemediation) -> None:
    remediating = argparse.Namespace(
        procedure=configuration.procedures.get(REMEDIATE_SLOT, REMEDIATE_PROCEDURE),
        slot=REMEDIATE_SLOT,
        project=action.project,
        cwd=action.worktree,
        brief=None,
        arguments=(f"pr={action.pr}", f"task=@TASK.{action.task}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    run(remediating, runtime)
    append_event(runtime.paths, runtime.now, TaskState(wave=action.wave, task=action.task, state=FIXING_STATE))


def _read_forge_of(runtime: Runtime, project_name: str) -> str:
    return read_project_forge(find_project(read_projects(runtime), project_name))


def _read_check_logs(runtime: Runtime, configuration: Configuration, action: LaunchCheckRepair) -> list[dict]:
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    return ask_check_logs(
        runtime.resolve_plugin("forge", forge_name),
        forge_name,
        CheckLogsQuery(
            repository=read_project_field(project, PATH_FIELD),
            number=action.pr,
            checks=action.checks,
            lines=CHECK_LOG_LINES,
            environment=read_forge_environment(configuration, ForgeSlot(forge_name, CLI_KEY), runtime),
        ),
        runtime,
    )


def _launch_check_repair(runtime: Runtime, configuration: Configuration, action: LaunchCheckRepair) -> None:
    logs = _read_check_logs(runtime, configuration, action)
    repairing = argparse.Namespace(
        procedure=configuration.procedures.get(BUILD_SLOT, BUILD_PROCEDURE),
        slot=BUILD_SLOT,
        project=action.project,
        cwd=action.worktree,
        brief=str(write_repair_brief(runtime.paths.state_root, action, logs)),
        arguments=(f"task=@TASK.{action.task}", f"base={action.branch}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    run(repairing, runtime)
    append_event(runtime.paths, runtime.now, TaskState(wave=action.wave, task=action.task, state=FIXING_STATE))


def _rebuild_task(runtime: Runtime, configuration: Configuration, action: RebuildTask) -> None:
    rebuilding = argparse.Namespace(
        procedure=configuration.procedures.get(BUILD_SLOT, BUILD_PROCEDURE),
        slot=BUILD_SLOT,
        project=action.project,
        cwd=action.worktree,
        brief=str(write_rebuild_brief(runtime.paths.state_root, action)),
        arguments=(f"task=@TASK.{action.task}", f"base={action.base}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    run(rebuilding, runtime)
    append_event(
        runtime.paths,
        runtime.now,
        TaskState(wave=action.wave, task=action.task, state=FIXING_STATE, reason=action.reason),
    )


def _launch_rebase(runtime: Runtime, configuration: Configuration, action: RebaseTask) -> None:
    rebasing = argparse.Namespace(
        procedure=configuration.procedures.get(REBASE_SLOT, REBASE_PROCEDURE),
        slot=REBASE_SLOT,
        project=action.project,
        cwd=action.worktree,
        brief=None,
        arguments=(f"pr={action.pr}", f"task=@TASK.{action.task}"),
        run_id=None,
        wave=action.wave,
        task=action.task,
        detach=True,
        resume=False,
        fallback=action.on_fallback,
    )
    run(rebasing, runtime)
    append_event(runtime.paths, runtime.now, TaskState(wave=action.wave, task=action.task, state=FIXING_STATE))


def _rebase_task(runtime: Runtime, configuration: Configuration, action: RebaseTask) -> HoldingHead | None:
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    environment = read_forge_environment(configuration, ForgeSlot(forge_name, CLI_KEY), runtime)
    login = ask_forge_account(runtime.resolve_plugin("forge", forge_name), forge_name, environment, runtime).login
    rebase = rebase_task(runtime, action, environment, list_branch_check_runs(runtime, configuration, project))
    if rebase.held_by is not None:
        sys.stderr.write(
            f"brigade tick: the catch-up of @TASK.{action.task} waits: {describe_holding_head(rebase.held_by)}\n"
        )
        repair_red_head(runtime, configuration, find_project(read_projects(runtime), action.project), rebase.held_by)
        return rebase.held_by
    head = rebase.head
    if head is not None:
        append_event(
            runtime.paths,
            runtime.now,
            TaskRebased(wave=action.wave, task=action.task, before=action.head, after=head, login=login),
        )
        _record_task_state(
            runtime, RecordTaskState(wave=action.wave, task=action.task, state=PR_OPEN_STATE, reason=None)
        )
    else:
        _launch_rebase(runtime, configuration, action)
    return NOT_HELD


def _resume_task_run(runtime: Runtime, action: ResumeTaskRun) -> None:
    record = RunRecord.from_document(
        read_run_document(
            runtime.paths.state_root / RUNS_DIRECTORY / action.run / RUN_RECORD_FILE, "run record", RUN_RECORD_SHAPE
        )
    )
    resuming = argparse.Namespace(
        procedure=record.procedure_path,
        slot=record.slot,
        project=record.project,
        cwd=record.cwd,
        brief=record.brief,
        arguments=tuple(f"{key}={value}" for key, value in record.arguments.items()),
        run_id=record.run,
        wave=record.wave,
        task=record.task,
        detach=True,
        resume=True,
        fallback=action.on_fallback,
    )
    append_event(
        runtime.paths,
        runtime.now,
        TaskState(wave=action.wave, task=action.task, state=action.state, reason=action.reason),
    )
    run(resuming, runtime)


def _launch_order_run(runtime: Runtime, order: Order, recipe: dict) -> str:
    run_id = create_run_id(runtime.now)
    start_order_run(runtime, order, recipe, run_id)
    detach_order_run(runtime, order.name, run_id)
    return run_id


def _launch_study_run(runtime: Runtime, study: Study) -> str:
    return _launch_order_run(runtime, describe_study_order(study), read_study_recipe(study))


def _launch_study(runtime: Runtime, action: LaunchStudy) -> None:
    _launch_study_run(runtime, read_study(runtime, action.study))


def _launch_order(runtime: Runtime, action: LaunchOrder) -> None:
    resolved = resolve_order(runtime, read_order(runtime, action.order))
    require_playable_recipe(resolved.order.recipe, resolved.recipe, equip_recipe_resolvers(resolved.project, runtime))
    _launch_order_run(runtime, resolved.order, resolved.recipe)
    dismiss_recipe_signals(runtime, action.order)


def _park_order(runtime: Runtime, action: ParkOrder) -> None:
    order = read_order(runtime, action.order)
    park_order(
        runtime,
        OrderParked(
            project=order.project, kind=order.recipe, order=order.name, run=None, step=None, reason=action.reason
        ),
    )


def _report_milestone(runtime: Runtime, configuration: Configuration, action: ReportMilestone) -> None:
    project = find_project(read_projects(runtime), action.order.project)
    order = dataclasses.replace(action.order, reads_pull_requests=is_on_a_forge(project))
    run_id = _launch_study_run(runtime, describe_milestone_report(order))
    login = read_cli_login(configuration, read_project_forge(project), runtime) if is_on_a_forge(project) else NO_LOGIN
    append_event(
        runtime.paths,
        runtime.now,
        MilestoneReported(project=order.project, milestone=order.milestone, run=run_id, login=login),
    )


def _report_task(runtime: Runtime, configuration: Configuration, action: ReportTask) -> None:
    order = action.order
    run_id = _launch_study_run(runtime, describe_task_report(order))
    project = find_project(read_projects(runtime), order.project)
    login = read_cli_login(configuration, read_project_forge(project), runtime) if is_on_a_forge(project) else NO_LOGIN
    append_event(
        runtime.paths, runtime.now, TaskReported(project=order.project, task=order.task, run=run_id, login=login)
    )


def _close_wave(runtime: Runtime, action: CloseWave) -> None:
    append_event(runtime.paths, runtime.now, WaveClosed(wave=action.wave))


def _record_task_state(runtime: Runtime, action: RecordTaskState) -> None:
    append_event(
        runtime.paths,
        runtime.now,
        TaskState(wave=action.wave, task=action.task, state=action.state, reason=action.reason),
    )


def _carry_opened_pull_request(runtime: Runtime, action: CarryOpenedPullRequest) -> None:
    append_event(runtime.paths, runtime.now, dataclasses.replace(action.opened, wave=action.wave))


def _preflight(runtime: Runtime, configuration: Configuration, action: RunPreflight) -> dict:
    project = find_project(read_projects(runtime), action.project)
    if read_project_forge(project) == NO_FORGE:
        return preflight_task_branch(
            runtime,
            BranchPreflightDemand(
                project=project,
                task=action.task,
                task_branch=action.task_branch,
                base_branch=action.branch,
                configuration=configuration,
            ),
        )
    return preflight_pull_request(
        runtime,
        PreflightDemand(
            project=project,
            task=action.task,
            base_branch=action.branch,
            pr=action.pr,
            equipment=equip_registered_collector(project, configuration, runtime),
            plugins=equip_preflight(runtime),
        ),
    )


def _describe_recorded_check(check: dict) -> dict:
    if "commands" not in check:
        return check
    commands = [{"command": command["command"], "exit_code": command["exit_code"]} for command in check["commands"]]
    return {**check, "commands": commands}


def _run_preflight(runtime: Runtime, configuration: Configuration, action: RunPreflight) -> None:
    findings = _preflight(runtime, configuration, action)
    append_event(
        runtime.paths,
        runtime.now,
        TaskPreflighted(
            project=action.project,
            wave=action.wave,
            task=action.task,
            pr=action.pr,
            head=findings["head"],
            checks=tuple(map(_describe_recorded_check, findings["checks"])),
        ),
    )
    if all(check["result"] != FAILED_RESULT for check in findings["checks"]):
        _record_task_state(
            runtime, RecordTaskState(wave=action.wave, task=action.task, state=VERIFYING_STATE, reason=None)
        )


def _count_review_rounds(runtime: Runtime, action: MergePullRequest | MergeTaskBranch) -> int:
    return sum(
        1
        for entry in runtime.read_ledger(runtime.paths.state_root).entries
        if isinstance(entry.event, TaskVerdict) and entry.event.wave == action.wave and entry.event.task == action.task
    )


def _merge_on_the_forge(runtime: Runtime, configuration: Configuration, action: MergePullRequest) -> str:
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    forge = runtime.resolve_plugin("forge", forge_name)
    environment = read_forge_environment(configuration, ForgeSlot(forge_name, CLI_KEY), runtime)
    login = ask_forge_account(forge, forge_name, environment, runtime).login
    forge.merge_pull_request(
        {
            "repository": read_project_field(project, PATH_FIELD),
            "number": action.pr,
            "method": action.method,
            "head": action.head,
            "environment": environment,
        },
        runtime,
    )
    return login


def _merge_pull_request(runtime: Runtime, configuration: Configuration, action: MergePullRequest) -> None:
    login = _merge_on_the_forge(runtime, configuration, action)
    append_event(
        runtime.paths,
        runtime.now,
        PrMerged(
            project=action.project,
            wave=action.wave,
            task=action.task,
            pr=action.pr,
            rounds=_count_review_rounds(runtime, action),
            login=login,
        ),
    )
    _record_task_state(runtime, RecordTaskState(wave=action.wave, task=action.task, state=MERGED_STATE, reason=None))


def _park_a_conflicted_merge(runtime: Runtime, action: MergeTaskBranch) -> None:
    _park_task(
        runtime,
        ParkTask(wave=action.wave, task=action.task, reason=f"the merge into {action.branch} conflicted", blockers=()),
    )


def _merge_task_branch(runtime: Runtime, configuration: Configuration, action: MergeTaskBranch) -> None:
    repository = Path(read_project_field(find_project(read_projects(runtime), action.project), PATH_FIELD))
    merge = TaskBranchMerge(
        repository=repository,
        worktree=locate_branch_worktree(repository, configuration.worktree_root, action.branch),
        branch=action.branch,
        head=action.head,
        method=action.method,
        message=f"merge @TASK.{action.task} into {action.branch}",
    )
    with hold_lock(locate_worktrees_lock(runtime.paths.lock_directory, action.project)):
        merged = merge_task_branch(runtime.run_process, merge)
    if not merged:
        _park_a_conflicted_merge(runtime, action)
        return
    append_event(
        runtime.paths,
        runtime.now,
        PrMerged(
            project=action.project,
            wave=action.wave,
            task=action.task,
            rounds=_count_review_rounds(runtime, action),
            login=NO_LOGIN,
        ),
    )
    _record_task_state(runtime, RecordTaskState(wave=action.wave, task=action.task, state=MERGED_STATE, reason=None))


def _open_merge_worktree(runtime: Runtime, action: OpenMergeWorktree) -> None:
    repository = Path(read_project_field(find_project(read_projects(runtime), action.project), PATH_FIELD))
    worktree = BranchWorktree(path=Path(action.path), branch=action.branch, start=action.branch)
    with hold_lock(locate_worktrees_lock(runtime.paths.lock_directory, action.project)):
        add_worktree_on_branch(runtime.run_process, repository, worktree)


def _close_milestone(runtime: Runtime, action: CloseMilestone) -> None:
    deliver_patterns(runtime, WaveDelivery(project=action.project, milestones=(action.milestone,)))
    append_event(
        runtime.paths, runtime.now, MilestoneClosed(project=action.project, milestone=action.milestone, pr=action.pr)
    )


def _describe_milestone_pull_request(
    runtime: Runtime, configuration: Configuration, action: DescribeMilestonePullRequest
) -> None:
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    forge = runtime.resolve_plugin(FORGE_KIND, forge_name)
    environment = read_forge_environment(configuration, ForgeSlot(forge_name, CLI_KEY), runtime)
    repository = read_project_field(project, PATH_FIELD)
    read_environment = _cache_forge_environment(runtime, configuration, forge_name)
    locate_forge_branch(runtime.run_process, project, action.branch, read_environment)
    pull_requests = PullRequestTitles(forge=forge, repository=repository, environment=environment, runtime=runtime)
    title = _compose_the_milestone_title(runtime, configuration, action)
    if pull_requests.read_title(action.pr) != title:
        forge.edit_pull_request(
            {"repository": repository, "number": action.pr, "title": title, "environment": environment}, runtime
        )
    login = ask_forge_account(forge, forge_name, environment, runtime).login
    append_event(
        runtime.paths,
        runtime.now,
        MilestonePrDescribed(
            project=action.project, milestone=action.milestone, pr=action.pr, head=action.head, login=login
        ),
    )


def _compose_the_milestone_title(
    runtime: Runtime, configuration: Configuration, action: DescribeMilestonePullRequest
) -> str:
    query = argparse.Namespace(project=action.project, ref=action.head, worktree=None)
    return compose_milestone_title(
        MilestoneTitleDemand(
            run_process=runtime.run_process,
            root=prepare_project_tree(query, configuration, runtime).root,
            milestone=action.milestone,
        )
    )


def _cache_forge_environment(runtime: Runtime, configuration: Configuration, forge_name: str) -> Callable[[str], dict]:
    return functools.cache(lambda key: read_forge_environment(configuration, ForgeSlot(forge_name, key), runtime))


def _preflight_wave(runtime: Runtime, project: Entity) -> PreflightOutcome:
    path = Path(read_project_field(project, PATH_FIELD))
    run = PreflightRun(
        name=WAVE_PREFLIGHT,
        project=path,
        parameters=NO_PREFLIGHT_PARAMETERS,
        equipment=equip_collector(path, runtime),
        preflights=(functools.partial(read_preflight_file, BUILT_IN_PREFLIGHTS),),
        plugins=equip_preflight(runtime),
    )
    return run_preflight(run, runtime)


def _start_wave(runtime: Runtime, configuration: Configuration, action: StartWave) -> None:
    forge_name = _read_forge_of(runtime, action.project)
    start = WaveStart(
        project=action.project,
        tasks=(),
        configuration=configuration,
        read_environment=_cache_forge_environment(runtime, configuration, forge_name),
        read_login=functools.cache(lambda: read_cli_login(configuration, forge_name, runtime)),
    )
    project = find_project(read_projects(runtime), action.project)
    start_preflighted_wave(
        runtime,
        PreflightedWaveStart(
            preflight=lambda: _preflight_wave(runtime, project),
            start=lambda: start_project_wave(runtime, start, action.milestone),
        ),
    )


def _hold_milestone_rebase(
    runtime: Runtime, configuration: Configuration, action: RebaseMilestone, held_by: HoldingHead
) -> HoldingHead:
    sys.stderr.write(f"brigade tick: the rebase of {action.branch} waits: {describe_holding_head(held_by)}\n")
    repair_red_head(runtime, configuration, find_project(read_projects(runtime), action.project), held_by)
    return held_by


def _rebase_milestone(runtime: Runtime, configuration: Configuration, action: RebaseMilestone) -> HoldingHead | None:
    held: list[HoldingHead] = []
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    rebase = MilestoneBranchesRebase(
        project=project,
        milestone=action.milestone,
        branch=action.branch,
        worktree_root=configuration.worktree_root,
        read_environment=_cache_forge_environment(runtime, configuration, forge_name),
        is_run_live_on=lambda worktree: is_run_live_on(runtime.paths.state_root, worktree, is_recorded_process_alive),
        launch_rebase_run=lambda run: launch_branch_rebase(runtime, configuration, run),
        read_login=lambda: read_cli_login(configuration, forge_name, runtime),
        name_holding_head=lambda held_by: held.append(_hold_milestone_rebase(runtime, configuration, action, held_by)),
        list_check_runs=list_branch_check_runs(runtime, configuration, project),
    )
    outcome = rebase_milestone_branches(runtime, rebase)
    if outcome is not None:
        append_event(runtime.paths, runtime.now, outcome)
    return next(iter(held), NOT_HELD)


def _cut_milestone_branch(runtime: Runtime, configuration: Configuration, action: CutMilestoneBranch) -> None:
    project = find_project(read_projects(runtime), action.project)
    forge_name = read_project_forge(project)
    read_environment = _cache_forge_environment(runtime, configuration, forge_name)
    main = locate_project_main(runtime.run_process, project, read_environment)
    query = argparse.Namespace(project=project.name, ref=main, worktree=None)
    root = prepare_project_tree(query, configuration, runtime).root
    demand = MilestoneBranchDemand(
        project=project,
        milestone=read_entity(runtime.run_process, root, MILESTONE_TYPE, action.milestone),
        read_environment=read_environment,
        read_login=lambda: read_cli_login(configuration, forge_name, runtime),
    )
    cut_milestone_branch(runtime, demand)


def _park_task(runtime: Runtime, action: ParkTask) -> None:
    append_event(
        runtime.paths,
        runtime.now,
        TaskParked(wave=action.wave, task=action.task, reason=action.reason, blockers=action.blockers),
    )


def _collect_check_runs(runtime: Runtime, configuration: Configuration, action: CollectCheckRuns) -> None:
    project = find_project(read_projects(runtime), action.project)
    path = Path(read_project_field(project, PATH_FIELD))
    record_check_runs(
        runtime,
        CheckRunsRecording(
            project=action.project,
            path=path,
            collector=runtime.resolve_plugin(
                COLLECTOR_KIND, CHECK_RUNS_COLLECTOR, places=locate_collectors(path, runtime.paths)
            ),
            equipment=CollectorEquipment(
                configuration=configuration,
                forge=runtime.resolve_plugin("forge", read_project_forge(project)),
                forge_name=read_project_forge(project),
                resolve_client=lambda name: runtime.resolve_plugin(CLIENT_KIND, name),
            ),
        ),
    )


def _collect_review_threads(runtime: Runtime, configuration: Configuration, action: CollectReviewThreads) -> None:
    project = find_project(read_projects(runtime), action.project)
    repository = Path(read_project_field(project, PATH_FIELD))
    collector = runtime.resolve_plugin(
        COLLECTOR_KIND, REVIEW_THREADS_COLLECTOR, places=locate_collectors(repository, runtime.paths)
    )
    equipment = CollectorEquipment(
        configuration=configuration,
        forge=runtime.resolve_plugin(FORGE_KIND, read_project_forge(project)),
        forge_name=read_project_forge(project),
        resolve_client=lambda name: runtime.resolve_plugin(CLIENT_KIND, name),
    )
    inputs = CollectorInputs(project=repository, since=BEGINNING, parameters=NO_PARAMETERS)
    collection = collect_document(
        collector, CollectionRequest(inputs=inputs, refresh=NO_REFRESH, equipment=equipment), runtime
    )
    record_review_threads(runtime, action.project, collection.document["items"])


def _list_task_run_executors(runtime: Runtime, configuration: Configuration) -> dict:
    return {
        LaunchTask: lambda action: _launch_task(runtime, configuration, action),
        LaunchVerification: lambda action: _launch_verification(runtime, configuration, action),
        LaunchRemediation: lambda action: _launch_remediation(runtime, configuration, action),
        LaunchCheckRepair: lambda action: _launch_check_repair(runtime, configuration, action),
        RebaseTask: lambda action: _rebase_task(runtime, configuration, action),
        RebuildTask: lambda action: _rebuild_task(runtime, configuration, action),
    }


def _list_cleanup_executors(runtime: Runtime) -> dict:
    return {
        RemoveTaskWorktree: lambda action: remove_task_worktree(runtime, action),
        RemoveIntegrationBranch: lambda action: remove_integration_branch(runtime, action),
        RemoveLeftover: lambda action: remove_leftover(runtime, action),
        KeepBranch: lambda action: record_kept_branch(runtime, action),
        RecordGoneBase: lambda action: append_event(
            runtime.paths, runtime.now, BranchBaseGone(project=action.project, branch=action.branch, base=action.base)
        ),
    }


def _profile_kept_segment(runtime: Runtime, configuration: Configuration, action: ProfileKeptSegment) -> None:
    clients = BoundClients(configuration, resolve_client=lambda name: runtime.resolve_plugin(CLIENT_KIND, name))
    profile_kept_segment(runtime, clients, action)


def _list_recipe_executors(runtime: Runtime) -> dict:
    return {
        LaunchStudy: lambda action: _launch_study(runtime, action),
        LaunchOrder: lambda action: _launch_order(runtime, action),
        ParkOrder: lambda action: _park_order(runtime, action),
        StopOrderRun: lambda action: stop_order_run(runtime, action, runtime.signal_process),
    }


def _follow_check_runs(runtime: Runtime, configuration: Configuration, action: FollowCheckRuns) -> None:
    access = equip_project_forge(runtime, configuration)(find_project(read_projects(runtime), action.project))
    for line in follow_check_runs(runtime, access, action):
        sys.stderr.write(f"brigade tick: {line}\n")


def _list_record_executors(runtime: Runtime, configuration: Configuration) -> dict:
    return {
        SignalUndatedBranch: lambda action: record_undated_branch(runtime, action),
        SignalStall: lambda action: record_stall(runtime, action),
        ProfileKeptSegment: lambda action: _profile_kept_segment(runtime, configuration, action),
        FollowCheckRuns: lambda action: _follow_check_runs(runtime, configuration, action),
    }


def _list_executors(runtime: Runtime, configuration: Configuration) -> dict:
    return {
        RecordTaskState: lambda action: _record_task_state(runtime, action),
        CarryOpenedPullRequest: lambda action: _carry_opened_pull_request(runtime, action),
        ParkTask: lambda action: _park_task(runtime, action),
        **_list_cleanup_executors(runtime),
        RunPreflight: lambda action: _run_preflight(runtime, configuration, action),
        MergePullRequest: lambda action: _merge_pull_request(runtime, configuration, action),
        MergeTaskBranch: lambda action: _merge_task_branch(runtime, configuration, action),
        OpenMergeWorktree: lambda action: _open_merge_worktree(runtime, action),
        **_list_task_run_executors(runtime, configuration),
        **_list_recipe_executors(runtime),
        PauseWave: lambda action: pause_wave(runtime, action),
        ResumeWave: lambda action: append_event(
            runtime.paths, runtime.now, WaveResumed(wave=action.wave, reason=action.reason)
        ),
        ResumeTaskRun: lambda action: _resume_task_run(runtime, action),
        RebaseMilestone: lambda action: _rebase_milestone(runtime, configuration, action),
        StartWave: lambda action: _start_wave(runtime, configuration, action),
        CutMilestoneBranch: lambda action: _cut_milestone_branch(runtime, configuration, action),
        ReportMilestone: lambda action: _report_milestone(runtime, configuration, action),
        ReportTask: lambda action: _report_task(runtime, configuration, action),
        CloseWave: lambda action: _close_wave(runtime, action),
        CloseMilestone: lambda action: _close_milestone(runtime, action),
        DescribeMilestonePullRequest: lambda action: _describe_milestone_pull_request(runtime, configuration, action),
        CollectCheckRuns: lambda action: _collect_check_runs(runtime, configuration, action),
        CollectReviewThreads: lambda action: _collect_review_threads(runtime, configuration, action),
        **_list_record_executors(runtime, configuration),
    }


def _follow_pull_requests(runtime: Runtime, configuration: Configuration) -> Callable:
    find_followed_project = functools.cache(
        lambda repository: find_project_at(read_projects(runtime), Path(repository))
    )
    equip = equip_project_forge(runtime, configuration)

    def follow_pull_request(repository: str, branch: str) -> PullRequestFacts | None:
        project = find_followed_project(repository)
        if not is_on_a_forge(project):
            return NO_PULL_REQUEST_OFF_A_FORGE
        access = equip(project)
        query = PullRequestQuery(repository=repository, branch=branch, environment=access.environment)
        found = ask_pull_request(access.forge, access.forge_name, query, runtime)
        return NO_PULL_REQUEST_FOUND if found is None else count_followed_checks(access, found, runtime)

    return follow_pull_request


def _read_environment_of_project(runtime: Runtime, configuration: Configuration) -> Callable[[Entity, str], dict]:
    read_environment = functools.cache(
        lambda forge_name, key: read_forge_environment(configuration, ForgeSlot(forge_name, key), runtime)
    )
    return lambda project, key: read_environment(read_project_forge(project), key)


def _read_local_branches_of(runtime: Runtime, configuration: Configuration) -> Callable[[Entity], LocalBranches]:
    def read(project: Entity) -> LocalBranches:
        if not is_on_a_forge(project):
            repository = Path(read_project_field(project, PATH_FIELD))
            return LocalBranches(unproposed=list_local_branches(runtime.run_process, repository))
        forge_name = read_project_forge(project)
        equipment = CollectorEquipment(
            configuration=configuration,
            forge=runtime.resolve_plugin(FORGE_KIND, forge_name),
            forge_name=forge_name,
            resolve_client=lambda name: runtime.resolve_plugin(CLIENT_KIND, name),
        )
        return read_local_branches(project, equipment, runtime)

    return read


@dataclasses.dataclass(frozen=True)
class _AnsweringForge:
    runtime: Runtime
    silenced_projects: frozenset[str]


def _read_the_forge(answering: _AnsweringForge, configuration: Configuration) -> ForgeReaders:
    runtime = answering.runtime
    return ForgeReaders(
        read_pull_request=_follow_pull_requests(runtime, configuration),
        read_environment=_read_environment_of_project(runtime, configuration),
        read_local_branches=_read_local_branches_of(runtime, configuration),
        silenced_projects=answering.silenced_projects,
    )


def _resolve_the_forges(runtime: Runtime) -> dict[str, object]:
    names = {read_project_forge(project) for project in read_projects(runtime) if is_on_a_forge(project)}
    return {name: runtime.resolve_plugin(FORGE_KIND, name) for name in sorted(names)}


def _settle_the_forge_account(runtime: Runtime, configuration: Configuration) -> SettledForgeAccount:
    if not runtime.paths.schema_file.exists():
        return SettledForgeAccount()
    return settle_forge_account(
        runtime,
        ForgeAccountDemand(
            logins=tuple(dict.fromkeys(configuration.forge_accounts.values())),
            resolve_forges=lambda: _resolve_the_forges(runtime),
        ),
    )


def _list_silenced_projects(
    runtime: Runtime, configuration: Configuration, unanswered: tuple[UnansweredLogin, ...]
) -> frozenset[str]:
    if configuration.forge_accounts.get(CLI_KEY) not in {login.login for login in unanswered}:
        return NO_PROJECT_SILENCED
    return frozenset(project.name for project in filter(is_on_a_forge, read_projects(runtime)))


def _leave_out_the_unanswered_logins(
    runtime: Runtime, configuration: Configuration, unanswered: tuple[UnansweredLogin, ...]
) -> _AnsweringForge:
    logins = frozenset(login.login for login in unanswered)
    return _AnsweringForge(
        runtime=dataclasses.replace(runtime, resolve_plugin=silence_forge_logins(runtime.resolve_plugin, logins)),
        silenced_projects=_list_silenced_projects(runtime, configuration, unanswered),
    )


def _list_logins_left_unanswered(runtime: Runtime) -> tuple[UnansweredLogin, ...]:
    return list_unanswered_logins(
        runtime.read_ledger(runtime.paths.state_root).entries,
        read_forge_account_record(runtime.paths.forge_account_file),
    )


def _plan_check_runs_following(
    answering: _AnsweringForge, observed: dict[ObservedCheckRun, None], never_started: tuple[NeverStartedCheck, ...]
) -> tuple[FollowCheckRuns, ...]:
    runtime = answering.runtime
    if not runtime.paths.schema_file.exists():
        return ()
    answered = tuple(project for project in read_projects(runtime) if project.name not in answering.silenced_projects)
    return plan_check_runs_following(answered, tuple(observed), never_started)


def _keep_the_check_readings(answering: _AnsweringForge, observed: dict[ObservedCheckRun, None]) -> _AnsweringForge:
    runtime = answering.runtime
    keeping = dataclasses.replace(runtime, resolve_plugin=keep_check_readings(runtime.resolve_plugin, observed))
    return dataclasses.replace(answering, runtime=keeping)


def _find_order_recipe_refusal(runtime: Runtime, order: Order) -> str | None:
    resolved = resolve_order(runtime, order)
    return find_recipe_refusal(resolved.recipe, equip_recipe_resolvers(resolved.project, runtime))


def _plan_registered_connectors(answering: _AnsweringForge) -> tuple:
    runtime = answering.runtime
    if not runtime.paths.schema_file.exists():
        return ()
    return plan_connectors(
        tuple(project for project in read_projects(runtime) if project.name not in answering.silenced_projects)
    )


def _plan_kept_profiles(runtime: Runtime) -> tuple[ProfileKeptSegment, ...]:
    state_root = runtime.paths.state_root
    return plan_kept_profiles(state_root / RUNS_DIRECTORY, lambda: runtime.read_ledger(state_root).entries)


def _record_failure(runtime: Runtime, event: TickActionFailed) -> None:
    sys.stderr.write(f"brigade tick: {event.action} failed: {event.error}\n")
    record_action_failure(runtime, event)


def _name_the_blocked_milestone_rebases(snapshot: Snapshot) -> Snapshot:
    for milestone in snapshot.milestones:
        if milestone.behind_main and milestone.blocked_rebase is not None:
            sys.stderr.write(
                f"brigade tick: the rebase of {milestone.branch} is blocked: {milestone.blocked_rebase.question}\n"
            )
    return snapshot


def _build_named_snapshot(runtime: Runtime, configuration: Configuration, forge: ForgeReaders) -> Snapshot:
    return _name_the_blocked_milestone_rebases(_read_the_snapshot(runtime, configuration, forge))


def _hold_the_stall_signals(held: list[SignalStall], actions: tuple) -> tuple:
    held[:] = [action for action in actions if isinstance(action, SignalStall)]
    return tuple(action for action in actions if action not in held)


def _name_the_merge_commands(named: set[str], actions: tuple) -> tuple:
    commands = [action for action in actions if isinstance(action, NameMergeCommand)]
    named.update(command.command for command in commands)
    return tuple(action for action in actions if action not in commands)


def _keep_the_held_tasks(held: list[HeldTask], snapshot: Snapshot, actions: tuple) -> tuple:
    held[:] = list_held_tasks(snapshot, actions)
    return actions


def _leave_out_the_actions_on_hold(runtime: Runtime, planned: set[TickAction], actions: tuple) -> tuple:
    planned.update(identify_action(action) for action in actions)
    on_hold = [series.acted for series in list_actions_on_hold(runtime)]
    return tuple(action for action in actions if identify_action(action) not in on_hold)


def _end_the_actions_planned_no_more(runtime: Runtime, planned: set[TickAction], last_cycle: LastCycle) -> LastCycle:
    plan = TickPlan(planned=frozenset(planned), projects_read=last_cycle.snapshot.projects_read_whole)
    drop_unplanned_actions(runtime, plan)
    return dataclasses.replace(last_cycle, on_hold=list_actions_on_hold(runtime))


def _bind_the_executors(runtime: Runtime, configuration: Configuration) -> Callable:
    return functools.partial(
        apply_actions,
        executors=_list_executors(runtime, configuration),
        record_failure=lambda event: _record_failure(runtime, event),
        record_pass=lambda acted: record_action_pass(runtime, acted),
    )


def _read_the_snapshot(runtime: Runtime, configuration: Configuration, forge: ForgeReaders) -> Snapshot:
    snapshot = build_snapshot(runtime, configuration, forge, _find_order_recipe_refusal)
    return hold_launches(snapshot, list_actions_on_hold(runtime))


@dataclasses.dataclass(frozen=True)
class _KeptByTheCycles:
    merge_commands: set[str] = dataclasses.field(default_factory=set)
    stalls: list[SignalStall] = dataclasses.field(default_factory=list)
    held_tasks: list[HeldTask] = dataclasses.field(default_factory=list)
    planned: set[TickAction] = dataclasses.field(default_factory=set)


def _decide_the_cycle(runtime: Runtime, kept: _KeptByTheCycles, snapshot: Snapshot) -> tuple:
    decided = _keep_the_held_tasks(kept.held_tasks, snapshot, decide(snapshot))
    to_apply = _leave_out_the_actions_on_hold(runtime, kept.planned, decided)
    return _hold_the_stall_signals(kept.stalls, _name_the_merge_commands(kept.merge_commands, to_apply))


def _apply_the_actions_of_the_tick(answered: _AnsweringForge, configuration: Configuration) -> CyclesOutcome:
    observed: dict[ObservedCheckRun, None] = {}
    answering = _keep_the_check_readings(answered, observed)
    runtime = answering.runtime
    forge = _read_the_forge(answering, configuration)
    kept = _KeptByTheCycles()
    apply = _bind_the_executors(runtime, configuration)
    outcome = run_cycles(
        Cycles(
            build_snapshot=lambda: _build_named_snapshot(runtime, configuration, forge),
            decide=functools.partial(_decide_the_cycle, runtime, kept),
            apply=apply,
            cap=CYCLE_CAP,
        )
    )
    kept_profiles = _leave_out_the_actions_on_hold(runtime, kept.planned, _plan_kept_profiles(runtime))
    records = apply((*kept.stalls, *kept_profiles))
    planned_connectors = _plan_registered_connectors(answering)
    connectors = apply(_leave_out_the_actions_on_hold(runtime, kept.planned, planned_connectors))
    planned_following = _plan_check_runs_following(answering, observed, list_never_started_checks(outcome.last_cycle))
    following = apply(_leave_out_the_actions_on_hold(runtime, kept.planned, planned_following))
    return CyclesOutcome(
        actions_applied=outcome.actions_applied + records.applied + connectors.applied,
        actions_failed=outcome.actions_failed + len(records.failed) + len(connectors.failed) + len(following.failed),
        merge_commands=tuple(sorted(kept.merge_commands)),
        held_tasks=tuple(kept.held_tasks),
        last_cycle=_end_the_actions_planned_no_more(runtime, kept.planned, outcome.last_cycle),
    )


def _remember_the_live_blockers(read_live_blockers: Callable) -> Callable:
    blockers: dict[tuple[Path, str], tuple[str, ...]] = {}

    def read_once(run_process: Callable, root: Path, task: str) -> tuple[str, ...]:
        if (root, task) not in blockers:
            blockers[(root, task)] = read_live_blockers(run_process, root, task)
        return blockers[(root, task)]

    return read_once


def _remember_the_readings_of_the_tick(runtime: Runtime) -> Runtime:
    return dataclasses.replace(
        runtime,
        read_ledger=LedgerReadingKeeper(runtime.read_ledger).read,
        read_live_blockers=_remember_the_live_blockers(runtime.read_live_blockers),
        resolve_plugin=remember_forge_logins(runtime.resolve_plugin),
    )


@dataclasses.dataclass(frozen=True)
class _TickEnd:
    heartbeat: Heartbeat
    merge_commands: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class _WatchEnd:
    ts: str
    asleep_since: str


def _write_the_heartbeat(runtime: Runtime, started: float, outcome: CyclesOutcome) -> Heartbeat:
    heartbeat = Heartbeat(
        ts=format_instant(runtime.now),
        duration_ms=int((runtime.read_monotonic() - started) * 1000),
        actions_applied=outcome.actions_applied,
        actions_failed=outcome.actions_failed,
    )
    write_json_atomically(_locate_heartbeat(runtime), heartbeat.to_document())
    return heartbeat


def _run_full_tick(runtime: Runtime, started: float) -> _TickEnd:
    opening = open_full_tick(runtime, lambda: read_configuration(runtime, CONFIGURATION_OPTIONAL))
    configuration = opening.configuration
    settled = _settle_the_forge_account(runtime, configuration)
    answering = _leave_out_the_unanswered_logins(runtime, configuration, settled.unanswered)
    access = ForgeAccess(
        read_environment=_read_environment_of_project(answering.runtime, configuration),
        silenced_projects=answering.silenced_projects,
    )
    start = start_full_tick(answering.runtime, access)
    outcome = _apply_the_actions_of_the_tick(answering, configuration)
    outcome = dataclasses.replace(outcome, actions_applied=settled.recorded + outcome.actions_applied)
    write_json_atomically(
        runtime.paths.tasks_not_launched_file,
        TasksNotLaunched(ts=format_instant(runtime.now), tasks=outcome.held_tasks).to_document(),
    )
    disturbed = bool(settled.unanswered)
    end_full_tick(runtime, start, TickEnding(opening=opening, last_cycle=outcome.last_cycle, disturbed=disturbed))
    heartbeat = _write_the_heartbeat(runtime, started, outcome)
    return _TickEnd(heartbeat=heartbeat, merge_commands=outcome.merge_commands)


def _equip_environment(runtime: Runtime) -> Callable[[Entity, str], dict]:
    return _read_environment_of_project(runtime, read_configuration(runtime, CONFIGURATION_OPTIONAL))


def _tick(runtime: Runtime) -> _TickEnd | _WatchEnd | None:
    started = runtime.read_monotonic()
    with hold_lock_without_waiting(_locate_lock(runtime)) as acquired:
        if not acquired:
            return None
        runtime.trail.locate(_locate_trail(runtime))
        settle_registered_tools(runtime)
        remembering = _remember_the_readings_of_the_tick(runtime)
        record = read_sleep_record(runtime.paths.sleep_record_file)
        if record.sleep is not None and not watch_for_work(
            remembering, record, lambda: _equip_environment(remembering)
        ):
            return _WatchEnd(ts=format_instant(runtime.now), asleep_since=record.sleep.since)
        return _run_full_tick(remembering, started)


def _tick_once(runtime: Runtime) -> dict:
    ended = _tick(runtime)
    if ended is None:
        raise StandingDown(f"another tick holds {_locate_lock(runtime)}")
    if isinstance(ended, _WatchEnd):
        return {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "mode": "watch",
            "ts": ended.ts,
            "asleep_since": ended.asleep_since,
        }
    heartbeat = ended.heartbeat
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "mode": "once",
        "ts": heartbeat.ts,
        "duration_ms": heartbeat.duration_ms,
        "actions_applied": heartbeat.actions_applied,
        "actions_failed": heartbeat.actions_failed,
        "heartbeat": str(_locate_heartbeat(runtime)),
        "merge_commands": list(ended.merge_commands),
    }


DEFERRED_REBASES = (LaunchTask, RebaseTask, RebaseMilestone)


def _describe_decided_action(
    runtime: Runtime, list_check_runs_of: Callable[[Entity], Callable[[str, str], list[dict]]], action
) -> dict:
    decided = {"action": type(action).__name__, **dataclasses.asdict(action)}
    if not isinstance(action, DEFERRED_REBASES):
        return decided
    project = find_project(read_projects(runtime), action.project)
    held_by = find_holding_head(runtime, project, action, list_check_runs_of(project))
    if held_by is None:
        return decided
    return {**decided, "waits": describe_holding_head(held_by)}


def _list_waves_not_started(snapshot: Snapshot) -> list[dict]:
    holds = (
        (project, candidate, find_wave_start_hold(snapshot, project, candidate))
        for project in snapshot.projects
        for candidate in project.candidates
    )
    return [
        {"project": project.name, "milestone": candidate.milestone, "cause": cause}
        for project, candidate, cause in holds
        if cause is not None
    ]


def _describe_the_actions_on_hold(runtime: Runtime, plan: TickPlan) -> list[dict]:
    unplanned = list_unplanned_actions(runtime, plan)
    counted = read_action_series(runtime.read_ledger(runtime.paths.state_root).entries).values()
    return [
        {
            "acted": describe_tick_action(series.acted),
            "failures": series.failures,
            "error": series.error,
            "next_retry": format_instant(series.next_retry),
            "retry_requested": series.retry_requested,
        }
        for series in counted
        if series.is_on_hold and series not in unplanned
    ]


def _plan_dry(runtime: Runtime) -> dict:
    configuration = read_configuration(runtime, CONFIGURATION_OPTIONAL)
    answered = _leave_out_the_unanswered_logins(runtime, configuration, _list_logins_left_unanswered(runtime))
    unfollowed: dict[ObservedCheckRun, None] = {}
    answering = _keep_the_check_readings(answered, unfollowed)
    runtime = answering.runtime
    snapshot = _read_the_snapshot(runtime, configuration, _read_the_forge(answering, configuration))
    list_check_runs_of = functools.cache(lambda project: list_branch_check_runs(runtime, configuration, project))
    actions = decide(snapshot)
    planned: set[TickAction] = set()
    of_the_machine = (*_plan_registered_connectors(answering), *_plan_kept_profiles(runtime))
    decided = _leave_out_the_actions_on_hold(runtime, planned, (*actions, *of_the_machine))
    planned.update(map(identify_action, _plan_check_runs_following(answering, unfollowed, NO_NEVER_STARTED_CHECK)))
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "mode": "dry-run",
        "snapshot": snapshot.to_document(),
        "decisions": [_describe_decided_action(runtime, list_check_runs_of, action) for action in decided],
        "tasks_not_launched": [held.to_document() for held in list_held_tasks(snapshot, actions)],
        "halted_waves": [
            {"wave": wave.wave, "halt": describe_wave_halt(wave.wave, wave.pause)}
            for wave in snapshot.waves
            if wave.pause is not None
        ],
        "waves_not_started": _list_waves_not_started(snapshot),
        "actions_on_hold": _describe_the_actions_on_hold(
            runtime, TickPlan(planned=frozenset(planned), projects_read=snapshot.projects_read_whole)
        ),
    }


def _describe_the_watch(asleep_since: str) -> str:
    return f"asleep since {asleep_since}, nothing woke the tick"


def _tick_and_report(create_runtime: Callable[[], Runtime]) -> None:
    runtime = create_runtime()
    remove_expired_trails(runtime.paths, runtime.now)
    ended = _tick(runtime)
    if ended is None:
        sys.stderr.write(f"brigade tick: another tick holds {_locate_lock(runtime)}\n")
        return
    if isinstance(ended, _WatchEnd):
        sys.stderr.write(f"brigade tick: {ended.ts}: {_describe_the_watch(ended.asleep_since)}\n")
        sys.stderr.flush()
        return
    heartbeat = ended.heartbeat
    for command in ended.merge_commands:
        sys.stderr.write(f"brigade tick: to merge: {command}\n")
    sys.stderr.write(
        f"brigade tick: {heartbeat.ts}: {heartbeat.actions_applied} actions applied,"
        f" {heartbeat.actions_failed} failed in {heartbeat.duration_ms} ms\n"
    )
    sys.stderr.flush()


def _tick_in_loop(create_runtime: Callable[[], Runtime]) -> dict:
    ticks_attempted = repeat_until_signalled(
        lambda: run_reporting_failure(lambda: _tick_and_report(create_runtime), COMMAND_NAME), TICK_INTERVAL_S
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "mode": "loop", "ticks_attempted": ticks_attempted}


def _render_once(document: dict) -> list[str]:
    applied = f"{document['actions_applied']} actions applied, {document['actions_failed']} failed"
    return [
        f"tick {document['ts']}: {applied} in {document['duration_ms']} ms",
        *(f"to merge: {command}" for command in document["merge_commands"]),
    ]


def _render_section(title: str, lines: list[str]) -> list[str]:
    if not lines:
        return []
    return [title, *(f"  {line}" for line in lines)]


def _render_action_on_hold(held: dict) -> str:
    retried = "the next tick, as asked" if held["retry_requested"] else held["next_retry"]
    return f"{held['acted']}  failed {held['failures']} times in a row, tried again at {retried}: {held['error']}"


def _render_dry_run(document: dict) -> list[str]:
    snapshot_lines = [f"  {key}  {value}" for key, value in document["snapshot"].items() if key != "schema_version"]
    decision_lines = [f"  {action}" for action in document["decisions"]] or ["  no action"]
    waiting_lines = [
        *_render_section(
            "tasks not launched",
            [f"{held['wave']} {held['task']}  {held['cause']}" for held in document["tasks_not_launched"]],
        ),
        *_render_section("halted waves", [halted["halt"] for halted in document["halted_waves"]]),
        *_render_section(
            "waves not started",
            [
                f"@PROJECT.{wave['project']} {wave['milestone']}  {wave['cause']}"
                for wave in document["waves_not_started"]
            ],
        ),
        *_render_section("actions on hold", [_render_action_on_hold(held) for held in document["actions_on_hold"]]),
    ]
    return ["snapshot", *snapshot_lines, "decisions", *decision_lines, *waiting_lines]


def _render_watch(document: dict) -> list[str]:
    return [f"watch {document['ts']}: {_describe_the_watch(document['asleep_since'])}"]


def _render_loop(document: dict) -> list[str]:
    return [f"tick --loop: {document['ticks_attempted']} ticks attempted"]


RENDERERS = {"once": _render_once, "watch": _render_watch, "dry-run": _render_dry_run, "loop": _render_loop}


def _render_text(document: dict) -> str:
    return "\n".join(RENDERERS[document["mode"]](document))


def tick(request: argparse.Namespace, runtime: Runtime) -> dict:
    if request.log_file is not None:
        redirect_tick_output(Path(request.log_file))
    if request.mode == "once":
        return _tick_once(runtime)
    if request.mode == "dry-run":
        return _plan_dry(runtime)
    if request.mode == "loop":
        return _tick_in_loop(request.create_runtime)
    raise UsageError(f"unknown mode {request.mode!r}: --once, --dry-run or --loop")


COMMAND = Command(
    path=("tick",),
    help="decide and apply what the facts call for, once or in a loop",
    arguments=(
        ExclusiveArguments(
            (
                Argument(
                    ("--once",), {"dest": "mode", "action": "store_const", "const": "once", "help": "run one tick"}
                ),
                Argument(
                    ("--dry-run",),
                    {
                        "dest": "mode",
                        "action": "store_const",
                        "const": "dry-run",
                        "help": "print the snapshot and the decisions",
                    },
                ),
                Argument(
                    ("--loop",),
                    {
                        "dest": "mode",
                        "action": "store_const",
                        "const": "loop",
                        "help": "run a tick every five minutes until a signal",
                    },
                ),
            ),
            required=True,
        ),
        Argument(
            ("--log-file",),
            {"help": "append what the tick writes on stderr to this file, creating its directory, and print nothing"},
        ),
    ),
    run=tick,
    render_text=_render_text,
)
