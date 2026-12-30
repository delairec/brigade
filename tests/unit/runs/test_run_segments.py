import dataclasses
import json
import shutil
import signal
import sys
import tempfile
import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.ledger.budget_applied import BudgetApplied
from brigade.ledger.describe_role_budget import RoleBudget
from brigade.ledger.run_client_switched import RunClientSwitched
from brigade.runs.ask_progress import ask_progress
from brigade.runs.resolve_procedure import Procedure
from brigade.runs.run_segment import SegmentRecord
from brigade.runs.run_segments import run_segments
from brigade.system.stop_signal_receiver import StopSignalReceiver
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.recording_process_runner import RecordingProcessRunner
from tests.unit.runs.create_run_plan import RUN_ID, create_run_plan
from tests.value_matchers import PatternMatcher

PID_HELD_BY_NO_PROCESS = 2**31 - 1
LIMIT_ALREADY_REACHED_S = 0.0
UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
LAUNCH_OPERATIONS = ("launch-argv", "resume-argv")
RATE_LIMITED_SESSION = "rate-limited-session"
NO_SESSION_TO_RESUME = None
TASK_BRIEF = "Deliver S3 behind the feature flag of the shop.\n"
PROGRESS_OF_THE_FIRST_SEGMENT = "- the first segment is done\n"
REPORTED_USAGE = {
    "input_tokens": 120,
    "output_tokens": 3400,
    "cache_creation_input_tokens": 16778,
    "cache_read_input_tokens": 98000,
}
ROLE_DIGEST = "da7cc724d530669664decd8af3f657fc15665691731442c3be1776eb13e2c510"
PROCEDURE_DIGEST = "e395b77e8ab7354e4418d2e1bb9d6f5c5b4de99c417c8b5ac1bc588d5d5c4151"
ONE_DOT_PROCEDURE_DIGEST = "cdb4ee2aea69cc6a83331bbe96dc2caa9a299d21329efb0336fc02a82e1839a8"
NO_EDIT_TOOL = "the client names no edit tool"
ONE_DOT_PROCEDURE = Procedure(
    name="build-task", location="built-in", argument="build-task", capabilities=("read",), body="."
)
CAP_OF_FIVE_STEPS = RoleBudget(
    shipped=10, computed=5, applied=5, segments=6, restarts=3, growth=8000.0, restart_tokens=100000.0
)
CAP_OF_TWELVE_STEPS = RoleBudget(
    shipped=12, computed=None, applied=12, segments=0, restarts=0, growth=None, restart_tokens=None
)
UNREAD_PROFILE = {
    "schema_version": 1,
    "ts": "2026-10-19T09:00:00Z",
    "event": "run.profiled",
    "run": RUN_ID,
    "segment": 1,
    "finished_at": "2026-10-19T09:00:00Z",
    "reading": "nothing",
    "families": {},
    "checks": [],
}
LAUNCH = {
    "schema_version": 1,
    "argv": ["double-client", "--print"],
    "environment": {},
    "stdin": "the brief of the run",
    "session_id": None,
}


class ClientAnsweringOutcomesDouble:
    def __init__(self, outcomes: list[str]):
        self.outcomes = outcomes

    def answer(self, operation: str, request: dict) -> dict:
        if operation == "launch-argv":
            return LAUNCH
        if operation == "recorded-acts":
            raise BrigadeError(f"the scripted client adapter does not answer {operation}")
        return {
            "schema_version": 1,
            "outcome": self.outcomes.pop(0),
            "turns": 12,
            "usage": None,
            "session_id": "session-b73",
            "duration_ms": 4200,
            "cost_usd": None,
            "error_class": None,
            "reset": None,
            "message": None,
        }


class ExitedProcessDouble:
    pid = 4242

    def wait(self, **_limit) -> int:
        return 0


def spawn_an_exited_client(request) -> ExitedProcessDouble:
    request.stdout.write_text("the client finished the task", encoding="utf-8")
    request.stderr.write_text("", encoding="utf-8")
    return ExitedProcessDouble()


class RunSegmentsTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.paths = create_test_paths(self.root)
        self.git = RecordingProcessRunner()
        self.runtime = create_test_runtime(self.paths, run_process=self.git, spawn_process=spawn_an_exited_client)
        (self.root / "project").mkdir()

    def read_events(self) -> list[dict]:
        [ledger_file] = (self.paths.state_root / "ledger").glob("*.jsonl")
        return list(map(json.loads, ledger_file.read_text().splitlines()))

    def create_plan(
        self, outcomes: list[str], progress: str | None = None, client_double=ClientAnsweringOutcomesDouble, **changes
    ):
        plan = create_run_plan(self.root, client_adapter=client_double(outcomes), **changes)
        plan.run_directory.mkdir(parents=True)
        ask_progress(plan, "create_document", self.runtime)
        if progress is not None:
            plan.progress_file.write_text(progress)
        return plan


class RunSegmentsOfARunDoneInOneSegmentTest(RunSegmentsTestCase):
    def test_should_keep_the_result_of_its_segment_as_the_result_of_the_run(self):
        # Arrange
        plan = self.create_plan(["done"])

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="done",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )
        self.assertEqual(
            json.loads((plan.run_directory / "result.json").read_text()),
            {
                "schema_version": 3,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.finished",
                "run": RUN_ID,
                "segment": 1,
                "procedure": "build-task",
                "slot": "build",
                "role": "builder",
                "client": "fake",
                "project": None,
                "session": "session-b73",
                "main_turns": 12,
                "total_turns": None,
                "duration_ms": 0,
                "usage": None,
                "outcome": "done",
                "error_class": None,
                "exit": 0,
                "wave": None,
                "task": None,
                "role_digest": ROLE_DIGEST,
                "procedure_digest": PROCEDURE_DIGEST,
                "shipped_budget": 40,
                "nulls": {
                    "turns_to_first_edit": NO_EDIT_TOOL,
                    "tokens_to_first_edit": NO_EDIT_TOOL,
                    "project": "no project given",
                    "wave": "not launched by a wave",
                    "task": "not launched for a task",
                    "total_turns": "the client reads no transcript",
                    "usage": "the client reported no usage",
                    "error_class": "the run did not fail",
                },
            },
        )


class ClockDouble:
    def __init__(self):
        self.now_s = 1000.0

    def read(self) -> float:
        return self.now_s


class ProcessRunningForAMinuteDouble:
    pid = PID_HELD_BY_NO_PROCESS

    def __init__(self, clock: ClockDouble):
        self._clock = clock

    def wait(self, **_limit) -> int:
        self._clock.now_s += 60.0
        return 0


class RunSegmentsOfAClientRunningForAMinuteTest(RunSegmentsTestCase):
    def test_should_date_the_end_of_the_segment_in_its_profile(self):
        # Arrange
        clock = ClockDouble()

        def spawn_a_client_running_for_a_minute(request) -> ProcessRunningForAMinuteDouble:
            request.stdout.write_text("the client finished the task", encoding="utf-8")
            request.stderr.write_text("", encoding="utf-8")
            return ProcessRunningForAMinuteDouble(clock)

        runtime = dataclasses.replace(
            self.runtime, read_monotonic=clock.read, spawn_process=spawn_a_client_running_for_a_minute
        )
        plan = self.create_plan(["done"])

        # Act
        run_segments(plan, runtime, StopSignalReceiver())

        # Assert
        [profiled, _] = self.read_events()
        self.assertEqual(profiled["finished_at"], "2026-10-19T09:01:00Z")


class RunSegmentsOfARunHandedOverTest(RunSegmentsTestCase):
    def test_should_record_the_handover_and_stop_without_progress_to_resume_from(self):
        # Arrange
        plan = self.create_plan(["handed_over"], handovers=1)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "handed_over",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the client reported no error class",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "handed_over",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 40,
                },
            ],
        )

    def test_should_stop_once_the_handovers_are_spent(self):
        # Arrange
        plan = self.create_plan(["handed_over"], progress="- the test is written\n", handovers=0)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )

    def test_should_run_a_next_segment_while_the_progress_file_holds_an_entry(self):
        # Arrange
        plan = self.create_plan(["handed_over", "done"], progress="- the test is written\n", handovers=1)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="done",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )


class ClientRecordingLaunchesDouble(ClientAnsweringOutcomesDouble):
    def __init__(self, outcomes: list[str]):
        super().__init__(outcomes)
        self.launches = []

    def answer(self, operation: str, request: dict) -> dict:
        if operation in LAUNCH_OPERATIONS:
            self.launches.append(request)
            return LAUNCH
        return super().answer(operation, request)


class RunSegmentsOfAResumedRunTest(RunSegmentsTestCase):
    def create_resumed_plan(self, client: ClientRecordingLaunchesDouble, resumed_session: str | None):
        plan = create_run_plan(
            self.root,
            client_adapter=client,
            first_segment=2,
            resumed_session=resumed_session,
            handovers=2,
            brief=TASK_BRIEF,
        )
        plan.run_directory.mkdir(parents=True)
        ask_progress(plan, "create_document", self.runtime)
        plan.progress_file.write_text(PROGRESS_OF_THE_FIRST_SEGMENT)
        return plan

    def test_should_resume_its_first_segment_in_the_session_it_left_and_the_next_in_one_of_its_own(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["handed_over", "done"])
        plan = self.create_resumed_plan(client, RATE_LIMITED_SESSION)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches,
            [
                {
                    "schema_version": 1,
                    "worktree": f"{self.root}/project",
                    "brief": "# Progress so far\n"
                    "\n"
                    "- the first segment is done\n"
                    "\n"
                    "# Procedure build-task\n"
                    "\n"
                    "Deliver the task.\n"
                    "\n"
                    "# Brief\n"
                    "\n"
                    "Deliver S3 behind the feature flag of the shop.\n"
                    "\n"
                    "# Progress file\n"
                    "\n"
                    "The progress is the Markdown file "
                    f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md.\n"
                    "\n"
                    "- one entry per major step: what it did in one line, the facts it established, one line each and "
                    "five at most, and the next step as the procedure names it, complete at the end\n"
                    "- a fact is what the next segment needs and no command gives back\n"
                    "- never command output, a diff, the course of the step, a restatement of the brief or a fact an "
                    "earlier entry holds\n"
                    "- a handover entry holds what remains, one line per step not done, and the next step\n"
                    "\n"
                    "# Budget\n"
                    "\n"
                    "40 turns, the cap of your role for this segment.\n"
                    "\n"
                    "# End of segment\n"
                    "\n"
                    "End your final message on one of these lines: brigade-end: done once the work is delivered, "
                    "brigade-end: handed_over when a next segment resumes it from the progress file, brigade-end: "
                    "blocked when it waits for a ruling.\n",
                    "role": {
                        "name": "builder",
                        "package": "You build.",
                        "package_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/role.md",
                        "capabilities": ["read", "write"],
                        "reasoning": "standard",
                        "budget": 40,
                    },
                    "progress_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md",
                    "session_id": "rate-limited-session",
                    "stop_at": "2026-10-19T09:23:00Z",
                    "stop_hook": [
                        sys.executable,
                        "/srv/brigade/bin/brigade",
                        "run",
                        "stop-hook",
                        "--at",
                        "1792401780",
                    ],
                    "reasoning_table": {},
                    "settings": {},
                    "home": f"{self.root}/home",
                    "session_bus_address": None,
                    "login_shell_search_path": None,
                },
                {
                    "schema_version": 1,
                    "worktree": f"{self.root}/project",
                    "brief": "# Progress so far\n"
                    "\n"
                    "- the first segment is done\n"
                    "\n"
                    "# Procedure build-task\n"
                    "\n"
                    "Deliver the task.\n"
                    "\n"
                    "# Brief\n"
                    "\n"
                    "Deliver S3 behind the feature flag of the shop.\n"
                    "\n"
                    "# Progress file\n"
                    "\n"
                    "The progress is the Markdown file "
                    f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md.\n"
                    "\n"
                    "- one entry per major step: what it did in one line, the facts it established, one line each and "
                    "five at most, and the next step as the procedure names it, complete at the end\n"
                    "- a fact is what the next segment needs and no command gives back\n"
                    "- never command output, a diff, the course of the step, a restatement of the brief or a fact an "
                    "earlier entry holds\n"
                    "- a handover entry holds what remains, one line per step not done, and the next step\n"
                    "\n"
                    "# Budget\n"
                    "\n"
                    "40 turns, the cap of your role for this segment.\n"
                    "\n"
                    "# End of segment\n"
                    "\n"
                    "End your final message on one of these lines: brigade-end: done once the work is delivered, "
                    "brigade-end: handed_over when a next segment resumes it from the progress file, brigade-end: "
                    "blocked when it waits for a ruling.\n",
                    "role": {
                        "name": "builder",
                        "package": "You build.",
                        "package_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/role.md",
                        "capabilities": ["read", "write"],
                        "reasoning": "standard",
                        "budget": 40,
                    },
                    "progress_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md",
                    "session_id": PatternMatcher(UUID_PATTERN),
                    "stop_at": "2026-10-19T09:23:00Z",
                    "stop_hook": [
                        sys.executable,
                        "/srv/brigade/bin/brigade",
                        "run",
                        "stop-hook",
                        "--at",
                        "1792401780",
                    ],
                    "reasoning_table": {},
                    "settings": {},
                    "home": f"{self.root}/home",
                    "session_bus_address": None,
                    "login_shell_search_path": None,
                },
            ],
        )

    def test_should_relaunch_a_run_without_its_session_on_a_brief_opening_on_its_progress(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["done"])
        plan = self.create_resumed_plan(client, NO_SESSION_TO_RESUME)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=2,
                    outcome="done",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )
        self.assertEqual(
            client.launches,
            [
                {
                    "schema_version": 1,
                    "worktree": f"{self.root}/project",
                    "brief": "# Progress so far\n"
                    "\n"
                    "- the first segment is done\n"
                    "\n"
                    "# Procedure build-task\n"
                    "\n"
                    "Deliver the task.\n"
                    "\n"
                    "# Brief\n"
                    "\n"
                    "Deliver S3 behind the feature flag of the shop.\n"
                    "\n"
                    "# Progress file\n"
                    "\n"
                    "The progress is the Markdown file "
                    f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md.\n"
                    "\n"
                    "- one entry per major step: what it did in one line, the facts it established, one line each and "
                    "five at most, and the next step as the procedure names it, complete at the end\n"
                    "- a fact is what the next segment needs and no command gives back\n"
                    "- never command output, a diff, the course of the step, a restatement of the brief or a fact an "
                    "earlier entry holds\n"
                    "- a handover entry holds what remains, one line per step not done, and the next step\n"
                    "\n"
                    "# Budget\n"
                    "\n"
                    "40 turns, the cap of your role for this segment.\n"
                    "\n"
                    "# End of segment\n"
                    "\n"
                    "End your final message on one of these lines: brigade-end: done once the work is delivered, "
                    "brigade-end: handed_over when a next segment resumes it from the progress file, brigade-end: "
                    "blocked when it waits for a ruling.\n",
                    "role": {
                        "name": "builder",
                        "package": "You build.",
                        "package_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/role.md",
                        "capabilities": ["read", "write"],
                        "reasoning": "standard",
                        "budget": 40,
                    },
                    "progress_file": f"{self.root}/state/runs/20261019T090000Z-c0ffee/progress.md",
                    "session_id": PatternMatcher(UUID_PATTERN),
                    "stop_at": "2026-10-19T09:23:00Z",
                    "stop_hook": [
                        sys.executable,
                        "/srv/brigade/bin/brigade",
                        "run",
                        "stop-hook",
                        "--at",
                        "1792401780",
                    ],
                    "reasoning_table": {},
                    "settings": {},
                    "home": f"{self.root}/home",
                    "session_bus_address": None,
                    "login_shell_search_path": None,
                }
            ],
        )


class ProcessCutAtTheLimitDouble:
    pid = PID_HELD_BY_NO_PROCESS

    def wait(self, timeout: float) -> int:
        return -signal.SIGTERM


def spawn_a_client_outliving_the_limit(request) -> ProcessCutAtTheLimitDouble:
    request.stdout.write_text("Reading the task\n", encoding="utf-8")
    request.stderr.write_text("", encoding="utf-8")
    return ProcessCutAtTheLimitDouble()


class RunSegmentsCutOnTheClockTest(RunSegmentsTestCase):
    def setUp(self):
        super().setUp()
        self.runtime = create_test_runtime(
            self.paths, run_process=self.git, spawn_process=spawn_a_client_outliving_the_limit
        )

    def test_should_record_that_the_clock_cut_the_segment_at_the_wall_time_limit(self):
        # Arrange
        plan = self.create_plan(["done"], wall_limit_s=LIMIT_ALREADY_REACHED_S)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": None,
                    "main_turns": None,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "wall_limit",
                    "error_class": None,
                    "exit": None,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "session": "the client names no session at launch",
                        "main_turns": "the client reads no transcript",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reads no transcript",
                        "error_class": "cut at the wall-time limit",
                        "exit": "cut at the wall-time limit",
                    },
                    "message": "cut at the wall-time limit of 0 s",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "wall_limit_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 40,
                    "wall_limit_s": 0.0,
                },
            ],
        )

    def test_should_relaunch_a_segment_cut_on_the_clock_with_progress_up_to_the_last_handover(self):
        # Arrange
        plan = self.create_plan(
            ["done"], progress="- the test is written\n", handovers=2, wall_limit_s=LIMIT_ALREADY_REACHED_S
        )

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="wall_limit",
                    session_id=None,
                    client_steps=None,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message="cut at the wall-time limit of 0 s",
                    exit_code=None,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="wall_limit",
                    session_id=None,
                    client_steps=None,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message="cut at the wall-time limit of 0 s",
                    exit_code=None,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=3,
                    outcome="wall_limit",
                    session_id=None,
                    client_steps=None,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message="cut at the wall-time limit of 0 s",
                    exit_code=None,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )


class RunSegmentsStoppedAtTheSoftLimitTest(RunSegmentsTestCase):
    def test_should_record_that_the_clock_ended_the_segment_with_its_wall_time_limit(self):
        # Arrange
        plan = self.create_plan(["soft_limit"], wall_limit_s=4.0)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "soft_limit",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the client reported no error class",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "wall_limit_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 40,
                    "wall_limit_s": 4.0,
                },
            ],
        )

    def test_should_resume_a_segment_stopped_at_the_soft_limit_with_progress(self):
        # Arrange
        plan = self.create_plan(["soft_limit", "done"], progress="- the test is written\n", handovers=1)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="soft_limit",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="done",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )


class RunSegmentsOfARunThatSwitchedClientTest(RunSegmentsTestCase):
    def test_should_record_the_switch_of_the_client_before_its_first_segment(self):
        # Arrange
        switch = RunClientSwitched(
            run=RUN_ID,
            client_left="claude-code",
            model_left="opus",
            client_taken="vibe",
            model_taken="devstral",
            reason="rate_limit",
        )
        plan = self.create_plan(["done"], client_switched=switch)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events()[0],
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.client_switched",
                "run": RUN_ID,
                "client_left": "claude-code",
                "model_left": "opus",
                "client_taken": "vibe",
                "model_taken": "devstral",
                "reason": "rate_limit",
            },
        )


class RunSegmentsOfARunOnTheFallbackTest(RunSegmentsTestCase):
    def test_should_run_the_segment_after_a_handover_on_the_client_the_run_returns_to(self):
        # Arrange
        plan = self.create_plan(
            ["handed_over", "done"], progress="- the test is written\n", handovers=1, on_fallback=True
        )
        switch = RunClientSwitched(
            run=RUN_ID,
            client_left="fake",
            model_left="devstral",
            client_taken="claude-code",
            model_taken="opus",
            reason="reset",
        )
        on_the_client = dataclasses.replace(
            plan,
            client="claude-code",
            client_adapter=ClientAnsweringOutcomesDouble(["done"]),
            on_fallback=False,
            client_switched=switch,
            first_segment=2,
        )

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver(), return_to_client=lambda _: on_the_client)

        # Assert
        self.assertEqual(self.read_events()[-1]["client"], "claude-code")

    def test_should_record_the_return_to_the_client_before_the_segment_it_runs(self):
        # Arrange
        plan = self.create_plan(
            ["handed_over", "done"], progress="- the test is written\n", handovers=1, on_fallback=True
        )
        switch = RunClientSwitched(
            run=RUN_ID,
            client_left="fake",
            model_left="devstral",
            client_taken="claude-code",
            model_taken="opus",
            reason="reset",
        )
        on_the_client = dataclasses.replace(
            plan,
            client="claude-code",
            client_adapter=ClientAnsweringOutcomesDouble(["done"]),
            on_fallback=False,
            client_switched=switch,
            first_segment=2,
        )

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver(), return_to_client=lambda _: on_the_client)

        # Assert
        self.assertEqual(
            self.read_events()[3],
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.client_switched",
                "run": RUN_ID,
                "client_left": "fake",
                "model_left": "devstral",
                "client_taken": "claude-code",
                "model_taken": "opus",
                "reason": "reset",
            },
        )

    def test_should_keep_the_client_of_a_run_that_does_not_return_to_its_own(self):
        # Arrange
        plan = self.create_plan(["handed_over", "done"], progress="- the test is written\n", handovers=1)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver(), return_to_client=lambda unchanged: unchanged)

        # Assert
        self.assertEqual(self.read_events()[-1]["client"], "fake")


class RunSegmentsOfARoleWhoseCapChangedTest(RunSegmentsTestCase):
    def test_should_record_the_change_of_the_applied_cap_before_its_first_segment(self):
        # Arrange
        change = BudgetApplied(
            role="builder", before=10, after=5, segments=6, restarts=3, growth=8000.0, restart_tokens=100000.0
        )
        plan = self.create_plan(["done"], budget=CAP_OF_FIVE_STEPS, budget_applied=change)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events()[0],
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "budget.applied",
                "role": "builder",
                "before": 10,
                "after": 5,
                "segments": 6,
                "restarts": 3,
                "growth": 8000.0,
                "restart_tokens": 100000.0,
            },
        )


class RunSegmentsOverItsBudgetTest(RunSegmentsTestCase):
    def test_should_record_the_steps_beyond_the_budget(self):
        # Arrange
        plan = self.create_plan(["done"], procedure=ONE_DOT_PROCEDURE, budget=CAP_OF_FIVE_STEPS)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 10,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the run did not fail",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_exceeded",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 5,
                    "turns": 12,
                },
            ],
        )

    def test_should_measure_the_turns_against_the_applied_cap_below_the_shipped_budget(self):
        # Arrange
        cap_of_ten_turns = RoleBudget(
            shipped=15, computed=10, applied=10, segments=6, restarts=3, growth=8000.0, restart_tokens=400000.0
        )
        plan = self.create_plan(["done"], procedure=ONE_DOT_PROCEDURE, budget=cap_of_ten_turns)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 15,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the run did not fail",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_exceeded",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 10,
                    "turns": 12,
                },
            ],
        )

    def test_should_measure_the_turns_against_the_applied_cap_above_the_shipped_budget(self):
        # Arrange
        cap_of_twenty_turns = RoleBudget(
            shipped=10, computed=20, applied=20, segments=6, restarts=3, growth=2000.0, restart_tokens=400000.0
        )
        plan = self.create_plan(["done"], procedure=ONE_DOT_PROCEDURE, budget=cap_of_twenty_turns)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 10,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the run did not fail",
                    },
                },
            ],
        )

    def test_should_record_no_signal_for_a_segment_at_exactly_its_budget(self):
        # Arrange
        plan = self.create_plan(["done"], procedure=ONE_DOT_PROCEDURE, budget=CAP_OF_TWELVE_STEPS)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 12,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the run did not fail",
                    },
                },
            ],
        )

    def test_should_record_no_signal_for_the_steps_of_a_client_that_counts_none(self):
        # Arrange
        plan = self.create_plan(["done"], procedure=ONE_DOT_PROCEDURE, budget=CAP_OF_FIVE_STEPS, counts_steps=False)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": None,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 10,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "main_turns": "the client counts no turns and the client reads no transcript",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the run did not fail",
                    },
                },
            ],
        )


class RunSegmentsInADisposableWorktreeTest(RunSegmentsTestCase):
    def setUp(self):
        super().setUp()
        self.worktree = self.root / "state" / "runs" / RUN_ID / "worktree"
        self.project = str(self.root / "project")

    def test_should_add_the_worktree_before_and_remove_it_after(self):
        # Arrange
        plan = self.create_plan(["done"], disposable_worktree=True, worktree=self.worktree)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.git.commands,
            [
                (
                    self.project,
                    (
                        "git",
                        "worktree",
                        "add",
                        "--quiet",
                        "--detach",
                        "--lock",
                        "--reason",
                        "brigade run",
                        str(self.worktree),
                        "HEAD",
                    ),
                ),
                (self.project, ("git", "worktree", "remove", "--force", "--force", str(self.worktree))),
            ],
        )

    def test_should_hold_the_worktrees_lock_of_the_project_while_adding_and_removing_it(self):
        # Arrange
        plan = self.create_plan(["done"], disposable_worktree=True, worktree=self.worktree, project="shop")

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertCountEqual(
            self.paths.lock_directory.iterdir(),
            [self.paths.lock_directory / "ledger.lock", self.paths.lock_directory / "worktrees-shop.lock"],
        )

    def test_should_hold_no_worktrees_lock_for_a_run_outside_any_project(self):
        # Arrange
        plan = self.create_plan(["done"], disposable_worktree=True, worktree=self.worktree)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(list(self.paths.lock_directory.iterdir()), [self.paths.lock_directory / "ledger.lock"])


class ClientReportingUsageDouble(ClientAnsweringOutcomesDouble):
    def answer(self, operation: str, request: dict) -> dict:
        answer = super().answer(operation, request)
        if operation == "launch-argv":
            return answer
        return {**answer, "usage": REPORTED_USAGE}


class ClientFailingOnAnErrorClassDouble(ClientAnsweringOutcomesDouble):
    def answer(self, operation: str, request: dict) -> dict:
        answer = super().answer(operation, request)
        if operation == "launch-argv":
            return answer
        return {**answer, "outcome": "failed", "error_class": answer["outcome"]}


class RunSegmentsOfARunReportingItsStepsAndUsageTest(RunSegmentsTestCase):
    def test_should_append_the_finished_run_to_the_ledger(self):
        # Arrange
        plan = self.create_plan(["done"], client_double=ClientReportingUsageDouble)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "usage": REPORTED_USAGE,
                    "outcome": "done",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "duration_ms": 0,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "error_class": "the run did not fail",
                    },
                },
            ],
        )

    def test_should_keep_the_line_the_ledger_appended_as_the_result_of_the_segment_and_of_the_run(self):
        # Arrange
        plan = self.create_plan(["done"], client_double=ClientReportingUsageDouble)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            json.loads((plan.run_directory / "segments" / "1" / "result.json").read_text()),
            {
                "schema_version": 3,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.finished",
                "run": RUN_ID,
                "segment": 1,
                "procedure": "build-task",
                "slot": "build",
                "role": "builder",
                "client": "fake",
                "project": None,
                "session": "session-b73",
                "main_turns": 12,
                "total_turns": None,
                "duration_ms": 0,
                "usage": {
                    "input_tokens": 120,
                    "output_tokens": 3400,
                    "cache_creation_input_tokens": 16778,
                    "cache_read_input_tokens": 98000,
                },
                "outcome": "done",
                "error_class": None,
                "exit": 0,
                "wave": None,
                "task": None,
                "role_digest": ROLE_DIGEST,
                "procedure_digest": PROCEDURE_DIGEST,
                "shipped_budget": 40,
                "nulls": {
                    "turns_to_first_edit": NO_EDIT_TOOL,
                    "tokens_to_first_edit": NO_EDIT_TOOL,
                    "project": "no project given",
                    "wave": "not launched by a wave",
                    "task": "not launched for a task",
                    "total_turns": "the client reads no transcript",
                    "error_class": "the run did not fail",
                },
            },
        )
        self.assertEqual(
            json.loads((plan.run_directory / "result.json").read_text()),
            {
                "schema_version": 3,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.finished",
                "run": RUN_ID,
                "segment": 1,
                "procedure": "build-task",
                "slot": "build",
                "role": "builder",
                "client": "fake",
                "project": None,
                "session": "session-b73",
                "main_turns": 12,
                "total_turns": None,
                "duration_ms": 0,
                "usage": {
                    "input_tokens": 120,
                    "output_tokens": 3400,
                    "cache_creation_input_tokens": 16778,
                    "cache_read_input_tokens": 98000,
                },
                "outcome": "done",
                "error_class": None,
                "exit": 0,
                "wave": None,
                "task": None,
                "role_digest": ROLE_DIGEST,
                "procedure_digest": PROCEDURE_DIGEST,
                "shipped_budget": 40,
                "nulls": {
                    "turns_to_first_edit": NO_EDIT_TOOL,
                    "tokens_to_first_edit": NO_EDIT_TOOL,
                    "project": "no project given",
                    "wave": "not launched by a wave",
                    "task": "not launched for a task",
                    "total_turns": "the client reads no transcript",
                    "error_class": "the run did not fail",
                },
            },
        )


class RunSegmentsOfARunEndedOnTheStepCapTest(RunSegmentsTestCase):
    def test_should_relaunch_a_segment_ended_on_the_turn_cap_with_progress_up_to_the_last_handover(self):
        # Arrange
        plan = self.create_plan(
            ["turn_limit", "turn_limit", "turn_limit"],
            progress=PROGRESS_OF_THE_FIRST_SEGMENT,
            handovers=2,
            client_double=ClientFailingOnAnErrorClassDouble,
        )

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="turn_limit",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class="turn_limit",
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="turn_limit",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class="turn_limit",
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=3,
                    outcome="turn_limit",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class="turn_limit",
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )

    def test_should_append_one_finished_run_per_segment(self):
        # Arrange
        plan = self.create_plan(
            ["turn_limit", "turn_limit", "turn_limit"],
            progress=PROGRESS_OF_THE_FIRST_SEGMENT,
            handovers=2,
            client_double=ClientFailingOnAnErrorClassDouble,
        )

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "turn_limit",
                    "error_class": "turn_limit",
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 40,
                },
                {**UNREAD_PROFILE, "segment": 2},
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 2,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "turn_limit",
                    "error_class": "turn_limit",
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 2,
                    "budget": 40,
                },
                {**UNREAD_PROFILE, "segment": 3},
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 3,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "turn_limit",
                    "error_class": "turn_limit",
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 3,
                    "budget": 40,
                },
            ],
        )

    def test_should_not_relaunch_a_segment_ended_on_the_step_cap_with_an_empty_progress_file(self):
        # Arrange
        plan = self.create_plan(["turn_limit", "done"], handovers=2, client_double=ClientFailingOnAnErrorClassDouble)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="turn_limit",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class="turn_limit",
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )

    def test_should_record_the_budget_exceeded_then_the_step_cap_reached(self):
        # Arrange
        plan = self.create_plan(
            ["turn_limit"],
            procedure=ONE_DOT_PROCEDURE,
            budget=CAP_OF_FIVE_STEPS,
            client_double=ClientFailingOnAnErrorClassDouble,
        )

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "turn_limit",
                    "error_class": "turn_limit",
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": ONE_DOT_PROCEDURE_DIGEST,
                    "shipped_budget": 10,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_exceeded",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 5,
                    "turns": 12,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "budget_reached",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 5,
                },
            ],
        )

    def test_should_keep_the_step_cap_as_the_outcome_of_the_run(self):
        # Arrange
        plan = self.create_plan(["turn_limit"], client_double=ClientFailingOnAnErrorClassDouble)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            json.loads((plan.run_directory / "result.json").read_text()),
            {
                "schema_version": 3,
                "ts": "2026-10-19T09:00:00Z",
                "event": "run.finished",
                "run": RUN_ID,
                "segment": 1,
                "procedure": "build-task",
                "slot": "build",
                "role": "builder",
                "client": "fake",
                "project": None,
                "session": "session-b73",
                "main_turns": 12,
                "total_turns": None,
                "duration_ms": 0,
                "usage": None,
                "outcome": "turn_limit",
                "error_class": "turn_limit",
                "exit": 0,
                "wave": None,
                "task": None,
                "role_digest": ROLE_DIGEST,
                "procedure_digest": PROCEDURE_DIGEST,
                "shipped_budget": 40,
                "nulls": {
                    "turns_to_first_edit": NO_EDIT_TOOL,
                    "tokens_to_first_edit": NO_EDIT_TOOL,
                    "project": "no project given",
                    "wave": "not launched by a wave",
                    "task": "not launched for a task",
                    "total_turns": "the client reads no transcript",
                    "usage": "the client reported no usage",
                },
            },
        )


class RunSegmentsOfARunHandedOverAtEverySegmentTest(RunSegmentsTestCase):
    def test_should_stop_on_the_handover_of_the_last_segment(self):
        # Arrange
        plan = self.create_plan(
            ["handed_over", "handed_over", "handed_over"], progress=PROGRESS_OF_THE_FIRST_SEGMENT, handovers=2
        )

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=3,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )

    def test_should_count_the_handovers_of_a_resumed_run_from_its_first_resumed_segment(self):
        # Arrange
        plan = self.create_plan(
            ["handed_over", "handed_over", "handed_over", "handed_over"],
            progress=PROGRESS_OF_THE_FIRST_SEGMENT,
            handovers=2,
            first_segment=4,
        )

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=4,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=5,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=6,
                    outcome="handed_over",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )

    def test_should_open_the_brief_of_the_next_segment_on_the_progress_file(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["handed_over", "done"])
        plan = create_run_plan(self.root, client_adapter=client, handovers=1)
        plan.run_directory.mkdir(parents=True)
        ask_progress(plan, "create_document", self.runtime)
        plan.progress_file.write_text(PROGRESS_OF_THE_FIRST_SEGMENT)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches[1]["brief"],
            "# Progress so far\n\n"
            "- the first segment is done\n\n"
            "# Procedure build-task\n\n"
            "Deliver the task.\n\n"
            "# Progress file\n\n"
            f"The progress is the Markdown file {plan.progress_file}.\n\n"
            "- one entry per major step: what it did in one line, the facts it established, one line each and five"
            " at most, and the next step as the procedure names it, complete at the end\n"
            "- a fact is what the next segment needs and no command gives back\n"
            "- never command output, a diff, the course of the step, a restatement of the brief or a fact an earlier"
            " entry holds\n"
            "- a handover entry holds what remains, one line per step not done, and the next step\n\n"
            "# Budget\n\n"
            "40 turns, the cap of your role for this segment.\n\n"
            "# End of segment\n\n"
            "End your final message on one of these lines: brigade-end: done once the work is delivered,"
            " brigade-end: handed_over when a next segment resumes it from the progress file,"
            " brigade-end: blocked when it waits for a ruling.\n",
        )


class RunSegmentsOfASegmentEndedWithoutDeclarationTest(RunSegmentsTestCase):
    def test_should_relaunch_an_undeclared_segment_with_progress_up_to_the_last_handover(self):
        # Arrange
        plan = self.create_plan(
            ["undeclared", "undeclared", "undeclared"], progress=PROGRESS_OF_THE_FIRST_SEGMENT, handovers=2
        )

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="undeclared",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=2,
                    outcome="undeclared",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
                SegmentRecord(
                    number=3,
                    outcome="undeclared",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                ),
            ],
        )

    def test_should_not_relaunch_an_undeclared_segment_with_an_empty_progress_file(self):
        # Arrange
        plan = self.create_plan(["undeclared", "done"], handovers=2)

        # Act
        records = run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            records,
            [
                SegmentRecord(
                    number=1,
                    outcome="undeclared",
                    session_id="session-b73",
                    client_steps=12,
                    usage=None,
                    error_class=None,
                    reset=None,
                    message=None,
                    exit_code=0,
                    measured_ms=0,
                    cost_usd=None,
                    counted_steps=None,
                    uncounted="the client reads no transcript",
                    adapter_failure=None,
                )
            ],
        )

    def test_should_record_that_the_segment_ended_undeclared(self):
        # Arrange
        plan = self.create_plan(["undeclared"])

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            self.read_events(),
            [
                UNREAD_PROFILE,
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "run.finished",
                    "run": RUN_ID,
                    "segment": 1,
                    "procedure": "build-task",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b73",
                    "main_turns": 12,
                    "total_turns": None,
                    "duration_ms": 0,
                    "usage": None,
                    "outcome": "undeclared",
                    "error_class": None,
                    "exit": 0,
                    "wave": None,
                    "task": None,
                    "role_digest": ROLE_DIGEST,
                    "procedure_digest": PROCEDURE_DIGEST,
                    "shipped_budget": 40,
                    "nulls": {
                        "turns_to_first_edit": NO_EDIT_TOOL,
                        "tokens_to_first_edit": NO_EDIT_TOOL,
                        "project": "no project given",
                        "wave": "not launched by a wave",
                        "task": "not launched for a task",
                        "total_turns": "the client reads no transcript",
                        "usage": "the client reported no usage",
                        "error_class": "the client reported no error class",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "signal.recorded",
                    "signal": "undeclared",
                    "project": None,
                    "procedure": "build-task",
                    "run": RUN_ID,
                    "segment": 1,
                    "budget": 40,
                },
            ],
        )


class RunSegmentsOfASegmentEndedWithoutRelaunchTest(RunSegmentsTestCase):
    def test_should_stop_after_one_segment_whatever_its_progress(self):
        # Arrange
        rows = [
            (
                "blocked",
                "blocked",
                ClientAnsweringOutcomesDouble,
                [
                    SegmentRecord(
                        number=1,
                        outcome="blocked",
                        session_id="session-b73",
                        client_steps=12,
                        usage=None,
                        error_class=None,
                        reset=None,
                        message=None,
                        exit_code=0,
                        measured_ms=0,
                        cost_usd=None,
                        counted_steps=None,
                        uncounted="the client reads no transcript",
                        adapter_failure=None,
                    )
                ],
            ),
            (
                "failed on a client error",
                "execution",
                ClientFailingOnAnErrorClassDouble,
                [
                    SegmentRecord(
                        number=1,
                        outcome="failed",
                        session_id="session-b73",
                        client_steps=12,
                        usage=None,
                        error_class="execution",
                        reset=None,
                        message=None,
                        exit_code=0,
                        measured_ms=0,
                        cost_usd=None,
                        counted_steps=None,
                        uncounted="the client reads no transcript",
                        adapter_failure=None,
                    )
                ],
            ),
        ]
        for case, outcome, client_double, expected in rows:
            with self.subTest(case=case):
                # Arrange
                shutil.rmtree(self.root / "state", ignore_errors=True)
                plan = self.create_plan(
                    [outcome, "done"], progress=PROGRESS_OF_THE_FIRST_SEGMENT, handovers=2, client_double=client_double
                )

                # Act
                records = run_segments(plan, self.runtime, StopSignalReceiver())

                # Assert
                self.assertEqual(records, expected)


NOTE_OF_THE_FIRST_SEGMENT = '{"at": "2026-10-19T08:30:00Z", "text": "rebase onto main before the check"}\n'
NOTE_OF_THE_SECOND_SEGMENT = '{"at": "2026-10-19T08:45:00Z", "text": "the corpus of main holds two L016 errors"}\n'
NO_NOTE = None


class ClientAppendingNotesSpawnerDouble:
    def __init__(self, notes: list[str | None]):
        self.notes = notes

    def spawn(self, request) -> ExitedProcessDouble:
        note = self.notes.pop(0)
        if note is not None:
            with (Path(request.environment["BRIGADE_RUN_DIR"]) / "notes.jsonl").open("a") as notes:
                notes.write(note)
        return spawn_an_exited_client(request)


class RunSegmentsOfARunNotedWhileItRunsTest(RunSegmentsTestCase):
    def create_noted_plan(self, client: ClientRecordingLaunchesDouble, notes: list[str | None]):
        spawner = ClientAppendingNotesSpawnerDouble(notes)
        self.runtime = create_test_runtime(self.paths, run_process=self.git, spawn_process=spawner.spawn)
        plan = create_run_plan(self.root, client_adapter=client, handovers=2)
        plan.run_directory.mkdir(parents=True)
        ask_progress(plan, "create_document", self.runtime)
        plan.progress_file.write_text(PROGRESS_OF_THE_FIRST_SEGMENT)
        return plan

    def test_should_carry_the_note_in_the_brief_of_the_segment_after_the_handover_in_a_section_after_the_progress(
        self,
    ):
        # Arrange
        client = ClientRecordingLaunchesDouble(["handed_over", "done"])
        plan = self.create_noted_plan(client, [NOTE_OF_THE_FIRST_SEGMENT, NO_NOTE])

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches[1]["brief"],
            "# Progress so far\n\n"
            "- the first segment is done\n\n"
            "# Notes handed to the run\n\n"
            "- 2026-10-19T08:30:00Z: rebase onto main before the check\n\n"
            "# Procedure build-task\n\n"
            "Deliver the task.\n\n"
            "# Progress file\n\n"
            f"The progress is the Markdown file {plan.progress_file}.\n\n"
            "- one entry per major step: what it did in one line, the facts it established, one line each and five"
            " at most, and the next step as the procedure names it, complete at the end\n"
            "- a fact is what the next segment needs and no command gives back\n"
            "- never command output, a diff, the course of the step, a restatement of the brief or a fact an earlier"
            " entry holds\n"
            "- a handover entry holds what remains, one line per step not done, and the next step\n\n"
            "# Budget\n\n"
            "40 turns, the cap of your role for this segment.\n\n"
            "# End of segment\n\n"
            "End your final message on one of these lines: brigade-end: done once the work is delivered,"
            " brigade-end: handed_over when a next segment resumes it from the progress file,"
            " brigade-end: blocked when it waits for a ruling.\n",
        )

    def test_should_carry_in_the_brief_of_a_segment_only_the_notes_appended_since_the_brief_before(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["handed_over", "handed_over", "done"])
        plan = self.create_noted_plan(client, [NOTE_OF_THE_FIRST_SEGMENT, NOTE_OF_THE_SECOND_SEGMENT, NO_NOTE])

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches[2]["brief"],
            "# Progress so far\n\n"
            "- the first segment is done\n\n"
            "# Notes handed to the run\n\n"
            "- 2026-10-19T08:45:00Z: the corpus of main holds two L016 errors\n\n"
            "# Procedure build-task\n\n"
            "Deliver the task.\n\n"
            "# Progress file\n\n"
            f"The progress is the Markdown file {plan.progress_file}.\n\n"
            "- one entry per major step: what it did in one line, the facts it established, one line each and five"
            " at most, and the next step as the procedure names it, complete at the end\n"
            "- a fact is what the next segment needs and no command gives back\n"
            "- never command output, a diff, the course of the step, a restatement of the brief or a fact an earlier"
            " entry holds\n"
            "- a handover entry holds what remains, one line per step not done, and the next step\n\n"
            "# Budget\n\n"
            "40 turns, the cap of your role for this segment.\n\n"
            "# End of segment\n\n"
            "End your final message on one of these lines: brigade-end: done once the work is delivered,"
            " brigade-end: handed_over when a next segment resumes it from the progress file,"
            " brigade-end: blocked when it waits for a ruling.\n",
        )

    def test_should_carry_no_note_in_the_brief_of_the_segment_running_when_it_was_appended(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["done"])
        plan = self.create_noted_plan(client, [NOTE_OF_THE_FIRST_SEGMENT])

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches[0]["brief"],
            "# Procedure build-task\n\n"
            "Deliver the task.\n\n"
            "# Progress file\n\n"
            f"The progress is the Markdown file {plan.progress_file}.\n\n"
            "- one entry per major step: what it did in one line, the facts it established, one line each and five"
            " at most, and the next step as the procedure names it, complete at the end\n"
            "- a fact is what the next segment needs and no command gives back\n"
            "- never command output, a diff, the course of the step, a restatement of the brief or a fact an earlier"
            " entry holds\n"
            "- a handover entry holds what remains, one line per step not done, and the next step\n\n"
            "# Budget\n\n"
            "40 turns, the cap of your role for this segment.\n\n"
            "# End of segment\n\n"
            "End your final message on one of these lines: brigade-end: done once the work is delivered,"
            " brigade-end: handed_over when a next segment resumes it from the progress file,"
            " brigade-end: blocked when it waits for a ruling.\n",
        )


class RunSegmentsOfAResumedRunNotedBeforeItsResumeTest(RunSegmentsTestCase):
    def test_should_carry_in_the_brief_of_the_resumed_segment_the_notes_no_segment_before_carried(self):
        # Arrange
        client = ClientRecordingLaunchesDouble(["done"])
        plan = create_run_plan(self.root, client_adapter=client, first_segment=2, resumed_session=NO_SESSION_TO_RESUME)
        (plan.run_directory / "segments" / "1").mkdir(parents=True)
        (plan.run_directory / "segments" / "1" / "notes.json").write_text('{"carried": 1}\n')
        (plan.run_directory / "notes.jsonl").write_text(NOTE_OF_THE_FIRST_SEGMENT + NOTE_OF_THE_SECOND_SEGMENT)
        ask_progress(plan, "create_document", self.runtime)
        plan.progress_file.write_text(PROGRESS_OF_THE_FIRST_SEGMENT)

        # Act
        run_segments(plan, self.runtime, StopSignalReceiver())

        # Assert
        self.assertEqual(
            client.launches[0]["brief"],
            "# Progress so far\n\n"
            "- the first segment is done\n\n"
            "# Notes handed to the run\n\n"
            "- 2026-10-19T08:45:00Z: the corpus of main holds two L016 errors\n\n"
            "# Procedure build-task\n\n"
            "Deliver the task.\n\n"
            "# Progress file\n\n"
            f"The progress is the Markdown file {plan.progress_file}.\n\n"
            "- one entry per major step: what it did in one line, the facts it established, one line each and five"
            " at most, and the next step as the procedure names it, complete at the end\n"
            "- a fact is what the next segment needs and no command gives back\n"
            "- never command output, a diff, the course of the step, a restatement of the brief or a fact an earlier"
            " entry holds\n"
            "- a handover entry holds what remains, one line per step not done, and the next step\n\n"
            "# Budget\n\n"
            "40 turns, the cap of your role for this segment.\n\n"
            "# End of segment\n\n"
            "End your final message on one of these lines: brigade-end: done once the work is delivered,"
            " brigade-end: handed_over when a next segment resumes it from the progress file,"
            " brigade-end: blocked when it waits for a ruling.\n",
        )
