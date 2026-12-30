import dataclasses
import uuid
from dataclasses import dataclass
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.processes.is_failed_record import SUCCEEDED_EXIT_CODE
from brigade.runs.ask_progress import ask_progress
from brigade.runs.compose_brief import BriefParts, compose_brief
from brigade.runs.count_session_steps import SessionSteps, count_session_steps
from brigade.runs.date_worktree_change import date_worktree_change
from brigade.runs.decide_stop_at import decide_stop_at
from brigade.runs.describe_stop_hook import describe_stop_hook
from brigade.runs.locate_first_edit import FirstEdit, locate_first_edit
from brigade.runs.plan_run import RunPlan
from brigade.runs.run_locations import (
    BRIEF_FILE,
    ROLE_FILE,
    SEGMENTS_DIRECTORY,
    STDERR_FILE,
    STDOUT_FILE,
)
from brigade.runs.segment_journal_writer import SegmentJournalWriter
from brigade.runs.sum_session_usage import sum_session_usage
from brigade.runs.take_pending_notes import take_pending_notes
from brigade.runs.worktree_watch import NOT_SAMPLED, WorktreeWatch
from brigade.runtime import Runtime
from brigade.system.ask_named_client import ask_named_client
from brigade.system.client_command import ClientCommand
from brigade.system.client_question import ClientQuestion
from brigade.system.client_role import ClientRole
from brigade.system.create_directory import create_directory
from brigade.system.launch_argv_request import LaunchArgvRequest
from brigade.system.list_linked_tools import list_linked_tools
from brigade.system.parse_result_answer import ParseResultAnswer
from brigade.system.parse_result_request import ParseResultRequest
from brigade.system.paths import PROGRESS_FILE_VARIABLE, RUN_DIRECTORY_VARIABLE
from brigade.system.process_trace import CUT, EXITED, STOPPED, ProcessTrace
from brigade.system.reset_hour import ResetHour
from brigade.system.resume_argv_request import ResumeArgvRequest
from brigade.system.spawn_process import SpawnRequest
from brigade.system.stop_process_group import stop_process_group
from brigade.system.stop_signal_receiver import StopRequested, StopSignalReceiver
from brigade.system.token_usage import TokenUsage
from brigade.system.transcripts_answer import TranscriptsAnswer
from brigade.system.transcripts_request import TranscriptsRequest
from brigade.system.wait_within_limit import WallLimit, wait_within_limit
from brigade.system.write_text_file import write_text_file

FIRST_SEGMENT = 1
WALL_LIMIT_OUTCOME = "wall_limit"
STOPPED_OUTCOME = "stopped"
FAILED_OUTCOME = "failed"
STOPPED_BY_A_SIGNAL = "stopped by a signal"
NOT_LAUNCHED = "the client was never launched"
NOT_MEASURED_MS = 0
TURN_LIMIT = "turn_limit"
GRACE_BEFORE_KILL_S = 30.0
NO_TRANSCRIPT_READ = "the client reads no transcript"
NO_SESSION_REPORTED = "the client reported no session"
NO_SESSION_AT_LAUNCH = "the client names no session at launch"


@dataclass(frozen=True)
class SegmentRecord:
    number: int
    outcome: str
    session_id: str | None
    client_steps: int | None
    usage: TokenUsage | None
    error_class: str | None
    reset: ResetHour | None
    message: str | None
    exit_code: int | None
    measured_ms: int
    cost_usd: float | None
    counted_steps: SessionSteps | None
    uncounted: str | None
    adapter_failure: str | None
    first_edit: FirstEdit | None = None
    worktree: WorktreeWatch = NOT_SAMPLED


def _compose_segment_brief(plan: RunPlan, number: int, runtime: Runtime) -> str:
    progress = None if number == FIRST_SEGMENT else ask_progress(plan, "read_document", runtime).text
    return compose_brief(
        BriefParts(
            progress=progress,
            procedure=plan.procedure.name,
            procedure_body=plan.procedure.body,
            arguments=plan.arguments,
            brief=plan.brief,
            progress_description=ask_progress(plan, "describe_document", runtime).text,
            budget=plan.budget.applied,
            notes=tuple(take_pending_notes(plan.run_directory, number)),
            tools=list_linked_tools(runtime.paths),
        )
    )


def _describe_role(plan: RunPlan) -> ClientRole:
    return ClientRole(
        name=plan.role.role,
        package=plan.role.body,
        package_file=str(plan.run_directory / ROLE_FILE),
        capabilities=plan.capabilities,
        reasoning=plan.role.front_matter["reasoning"],
        budget=plan.budget.applied,
    )


def _ask_client(
    plan: RunPlan,
    runtime: Runtime,
    request: LaunchArgvRequest | ResumeArgvRequest | ParseResultRequest | TranscriptsRequest,
):
    return ask_named_client(plan.client_adapter, ClientQuestion(plan.client, request), plan.configuration, runtime)


def _read_transcripts(
    plan: RunPlan, runtime: Runtime, session_id: str | None, no_session: str
) -> tuple[TranscriptsAnswer | None, str | None]:
    if not plan.reads_transcripts:
        return None, NO_TRANSCRIPT_READ
    if session_id is None:
        return None, no_session
    try:
        return _ask_client(plan, runtime, TranscriptsRequest(session_id=session_id, worktree=str(plan.worktree))), None
    except BrigadeError as error:
        return None, f"the transcript could not be read: {error}"


def _count_steps(transcripts: TranscriptsAnswer | None) -> SessionSteps | None:
    return None if transcripts is None else count_session_steps(transcripts)


def _locate_first_edit(
    plan: RunPlan, transcripts: TranscriptsAnswer | None, worktree: WorktreeWatch
) -> FirstEdit | None:
    if transcripts is None:
        return None
    edited = locate_first_edit(transcripts.messages, plan.edit_tools, str(plan.progress_file), plan.worktree)
    changed = None if worktree.changed_at is None else date_worktree_change(transcripts.messages, worktree.changed_at)
    return min((edit for edit in (edited, changed) if edit is not None), key=lambda edit: edit.steps, default=None)


class WorktreeSampler:
    def __init__(self, plan: RunPlan, runtime: Runtime):
        self._plan = plan
        self._runtime = runtime
        self._launch_state = self._read_state()
        self._last_sample_read = self._launch_state is not None
        self._changed_at = None

    def _read_state(self):
        return self._runtime.read_worktree_state(self._plan.worktree, self._plan.progress_file)

    def sample(self) -> None:
        if self._launch_state is None or self._changed_at is not None:
            return
        state = self._read_state()
        self._last_sample_read = state is not None
        if self._last_sample_read and state != self._launch_state:
            self._changed_at = self._runtime.read_clock()

    def describe(self) -> WorktreeWatch:
        return WorktreeWatch(
            sampled=self._changed_at is not None or self._last_sample_read, changed_at=self._changed_at
        )


@dataclass(frozen=True)
class Ending:
    outcome: str
    message: str


@dataclass(frozen=True)
class SegmentContext:
    plan: RunPlan
    number: int
    runtime: Runtime
    directory: Path


@dataclass(frozen=True)
class ClientExit:
    exit_code: int | None
    outcome: str
    measured_ms: int
    worktree: WorktreeWatch


STOPPED_ENDING = Ending(outcome=STOPPED_OUTCOME, message=STOPPED_BY_A_SIGNAL)


def _describe_ending(number: int, ending: Ending, session_id: str | None, measured_ms: int) -> SegmentRecord:
    return SegmentRecord(
        number=number,
        outcome=ending.outcome,
        session_id=session_id,
        client_steps=None,
        usage=None,
        error_class=None,
        reset=None,
        message=ending.message,
        exit_code=None,
        measured_ms=measured_ms,
        cost_usd=None,
        counted_steps=None,
        uncounted=NOT_LAUNCHED,
        adapter_failure=None,
    )


def _measure_ending(plan: RunPlan, runtime: Runtime, ending: SegmentRecord, worktree: WorktreeWatch) -> SegmentRecord:
    transcripts, uncounted = _read_transcripts(plan, runtime, ending.session_id, NO_SESSION_AT_LAUNCH)
    return dataclasses.replace(
        ending,
        usage=None if transcripts is None else sum_session_usage(transcripts),
        counted_steps=_count_steps(transcripts),
        uncounted=uncounted,
        first_edit=_locate_first_edit(plan, transcripts, worktree),
        worktree=worktree,
    )


def _record_ending_before_launch(number: int, ending: Ending, session_id: str | None) -> SegmentRecord:
    return _describe_ending(number, ending, session_id, NOT_MEASURED_MS)


def _describe_launch(plan: RunPlan, number: int, runtime: Runtime, brief: str) -> LaunchArgvRequest | ResumeArgvRequest:
    resumes_session = number == plan.first_segment and plan.resumed_session is not None
    request = ResumeArgvRequest if resumes_session else LaunchArgvRequest
    stop_at = decide_stop_at(runtime.read_clock(), plan.wall_limit_s, plan.configuration.soft_limit_margin_s)
    return request(
        worktree=str(plan.worktree),
        brief=brief,
        role=_describe_role(plan),
        progress_file=str(plan.progress_file),
        session_id=plan.resumed_session if resumes_session else str(uuid.uuid4()),
        stop_at=stop_at,
        stop_hook=describe_stop_hook(runtime.entry_point, stop_at),
    )


def _wait_for_client(process, limit: WallLimit, on_poll, stop: StopSignalReceiver) -> tuple[int | None, str]:
    try:
        with stop.raising():
            exit_code = wait_within_limit(process, limit, stop.holding()(on_poll))
    except StopRequested:
        stop_process_group(process, limit.grace_before_kill_s)
        return None, STOPPED
    return exit_code, CUT if exit_code is None else EXITED


def _build_spawn_request(context: SegmentContext, launch: ClientCommand) -> SpawnRequest:
    plan = context.plan
    return SpawnRequest(
        argv=launch.argv,
        cwd=str(plan.worktree),
        environment={
            **launch.environment,
            **plan.forge_environment,
            PROGRESS_FILE_VARIABLE: str(plan.progress_file),
            RUN_DIRECTORY_VARIABLE: str(plan.run_directory),
        },
        stdin=launch.stdin,
        stdout=context.directory / STDOUT_FILE,
        stderr=context.directory / STDERR_FILE,
    )


def _keep_failed_stderr(request: SpawnRequest, outcome: str, exit_code: int | None) -> str | None:
    if outcome == EXITED and exit_code == SUCCEEDED_EXIT_CODE:
        return None
    return request.stderr.read_text(encoding="utf-8", errors="replace")


def _poll(journal: SegmentJournalWriter, sampler: WorktreeSampler) -> None:
    journal.write_complete_lines()
    sampler.sample()


def _follow_client(context: SegmentContext, request: SpawnRequest, stop: StopSignalReceiver) -> ClientExit:
    plan = context.plan
    runtime = context.runtime
    sampler = WorktreeSampler(plan, runtime)
    started = runtime.read_monotonic()
    process = runtime.spawn_process(request)
    journal = SegmentJournalWriter(plan, context.number, runtime, context.directory / STDOUT_FILE)
    journal.write_tools()
    limit = WallLimit(
        limit_s=plan.wall_limit_s, grace_before_kill_s=GRACE_BEFORE_KILL_S, poll_s=plan.configuration.log_poll_s
    )
    exit_code, outcome = _wait_for_client(process, limit, lambda: _poll(journal, sampler), stop)
    measured_ms = round((runtime.read_monotonic() - started) * 1000)
    sampler.sample()
    journal.write_rest()
    runtime.trail.append(
        ProcessTrace(
            request.argv,
            request.cwd,
            outcome,
            exit_code=exit_code,
            duration_ms=measured_ms,
            stderr=_keep_failed_stderr(request, outcome, exit_code),
        )
    )
    return ClientExit(exit_code=exit_code, outcome=outcome, measured_ms=measured_ms, worktree=sampler.describe())


def _describe_interruption(plan: RunPlan, outcome: str) -> Ending | None:
    if outcome == STOPPED:
        return STOPPED_ENDING
    if outcome == CUT:
        return Ending(outcome=WALL_LIMIT_OUTCOME, message=f"cut at the wall-time limit of {plan.wall_limit_s:g} s")
    return None


def _read_client_result(context: SegmentContext, launch: ClientCommand, client_exit: ClientExit) -> SegmentRecord:
    plan = context.plan
    runtime = context.runtime
    try:
        answer = _ask_client(
            plan,
            runtime,
            ParseResultRequest(
                exit_code=client_exit.exit_code,
                stdout=(context.directory / STDOUT_FILE).read_text(encoding="utf-8", errors="replace"),
                stderr=(context.directory / STDERR_FILE).read_text(encoding="utf-8", errors="replace"),
            ),
        )
    except BrigadeError as error:
        ending = Ending(outcome=FAILED_OUTCOME, message=str(error))
        described = _describe_ending(context.number, ending, launch.session_id, client_exit.measured_ms)
        record = _measure_ending(plan, runtime, described, client_exit.worktree)
        return dataclasses.replace(record, exit_code=client_exit.exit_code, adapter_failure=str(error))
    return _describe_answer(context, launch, client_exit, answer)


def _describe_answer(
    context: SegmentContext, launch: ClientCommand, client_exit: ClientExit, answer: ParseResultAnswer
) -> SegmentRecord:
    session_id = launch.session_id if answer.session_id is None else answer.session_id
    transcripts, uncounted = _read_transcripts(context.plan, context.runtime, session_id, NO_SESSION_REPORTED)
    return SegmentRecord(
        number=context.number,
        outcome=TURN_LIMIT if answer.error_class == TURN_LIMIT else answer.outcome,
        session_id=session_id,
        client_steps=answer.turns,
        usage=answer.usage,
        error_class=answer.error_class,
        reset=answer.reset,
        message=answer.message,
        exit_code=client_exit.exit_code,
        measured_ms=client_exit.measured_ms,
        cost_usd=answer.cost_usd,
        counted_steps=_count_steps(transcripts),
        uncounted=uncounted,
        adapter_failure=None,
        first_edit=_locate_first_edit(context.plan, transcripts, client_exit.worktree),
        worktree=client_exit.worktree,
    )


def _run_process(context: SegmentContext, stop: StopSignalReceiver) -> SegmentRecord:
    plan = context.plan
    runtime = context.runtime
    brief = _compose_segment_brief(plan, context.number, runtime)
    write_text_file(context.directory / BRIEF_FILE, brief)
    try:
        launch = _ask_client(plan, runtime, _describe_launch(plan, context.number, runtime, brief))
    except BrigadeError as error:
        failure = Ending(outcome=FAILED_OUTCOME, message=str(error))
        record = _record_ending_before_launch(context.number, failure, None)
        return dataclasses.replace(record, adapter_failure=str(error))
    request = _build_spawn_request(context, launch)
    if stop.requested:
        return _record_ending_before_launch(context.number, STOPPED_ENDING, launch.session_id)
    client_exit = _follow_client(context, request, stop)
    interruption = _describe_interruption(plan, client_exit.outcome)
    if interruption is not None:
        ending = _describe_ending(context.number, interruption, launch.session_id, client_exit.measured_ms)
        return _measure_ending(plan, runtime, ending, client_exit.worktree)
    return _read_client_result(context, launch, client_exit)


def run_segment(plan: RunPlan, number: int, runtime: Runtime, stop: StopSignalReceiver) -> SegmentRecord:
    segment_directory = plan.run_directory / SEGMENTS_DIRECTORY / str(number)
    create_directory(segment_directory)
    return _run_process(SegmentContext(plan=plan, number=number, runtime=runtime, directory=segment_directory), stop)
