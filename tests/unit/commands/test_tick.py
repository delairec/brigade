import contextlib
import dataclasses
import fcntl
import io
import json
import os
import signal
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import ANY

from brigade.collectors import pr_threads
from brigade.commands.tick import COMMAND
from brigade.errors import BrigadeError, CommandFailed, StandingDown, UsageError
from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.ledger.append_event import append_event
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.read_ledger import read_ledger
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.runs.record_run_pid import record_run_pid
from brigade.runtime import Runtime
from brigade.system.collector_places import locate_collectors
from brigade.system.resolve_collector import BuiltInCollector, resolve_collector
from brigade.system.run_process import ProcessRecord, ProcessRequest
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import Awaited, Sleep, SleepRecord
from tests.unit.commands.command_runtime import (
    ProcessAnswer,
    ScriptedProcessRunner,
    answer,
    answer_from_corpus,
    create_corpus_double,
    create_machine_double,
    write_ledger,
    write_operational_corpus,
)
from tests.unit.commands.create_plugin_resolver import create_plugin_resolver
from tests.unit.commands.run_directories import (
    FIRST_RUN,
    SECOND_RUN,
    create_run_record,
    create_run_result,
    create_unread_profile,
    write_run,
)
from tests.unit.commands.run_doubles import (
    CLIENT_AND_DOCUMENT_CONFIGURATION,
    TURN_COUNTING_PROBE,
    create_plugin_resolution,
)
from tests.unit.create_preflight_plugins import resolve_preflight_kinds_or
from tests.unit.create_recipe_outputs import create_recipe_outputs
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge
from tests.unit.forge_double import ForgeDouble, ForgeRequest
from tests.unit.inbox.map_statuses_by_fingerprint import map_statuses_by_fingerprint
from tests.unit.ledger_reader_double import LedgerReaderDouble
from tests.unit.list_recorded_actions import list_recorded_actions
from tests.unit.list_signal_statuses import list_signal_statuses
from tests.unit.plugin_double import PluginDouble
from tests.unit.select_argvs_opening_on import select_argvs_opening_on
from tests.unit.select_milestone_events import select_milestone_events
from tests.unit.select_reported_milestones import select_reported_milestones
from tests.unit.select_reported_tasks import select_reported_tasks
from tests.unit.spawned_process_double import SpawnedProcessDouble
from tests.unit.write_machine_configuration import write_machine_configuration

CONFIGURATION_OF_A_TWO_DAY_STALL = f"{CLIENT_AND_DOCUMENT_CONFIGURATION}stall_after = 2880\n"
GIT_PUSH = ("git", "push")
GIT_ADD = ("git", "add")
GIT_COMMIT = ("git", "commit")
STAGED_CHANGES_FOUND = 1
GIT_REBASE = ("git", "rebase")

LOOP_MODE = "loop"
STDOUT = 1
STDERR = 2
WAKE_THE_LOOP = signal.SIGUSR1


def _ignore_signal(_received, _frame) -> None:
    pass


def _create_runtime(root: Path, now: datetime) -> Runtime:
    return create_test_runtime(create_test_paths(root), now=now)


def _stop_the_loop_it_entered() -> Runtime:
    os.kill(os.getpid(), signal.SIGTERM)
    raise AssertionError("brigade tick entered the loop")


def _create_round_factory(rounds: list[tuple[Runtime, signal.Signals]]):
    remaining = iter(rounds)

    def create_runtime() -> Runtime:
        runtime, signal_to_receive = next(remaining)
        os.kill(os.getpid(), signal_to_receive)
        return runtime

    return create_runtime


class TickLoopTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        previous_handler = signal.signal(WAKE_THE_LOOP, _ignore_signal)
        self.addCleanup(signal.signal, signal.SIGUSR1, previous_handler)

    def test_should_give_each_round_a_runtime_of_its_own(self):
        # Arrange
        first_round = _create_runtime(self.root, datetime(2026, 10, 7, 9, 0, 0, tzinfo=UTC))
        second_round = _create_runtime(self.root, datetime(2026, 10, 7, 9, 5, 0, tzinfo=UTC))
        request = Namespace(
            log_file=None,
            mode=LOOP_MODE,
            create_runtime=_create_round_factory([(first_round, WAKE_THE_LOOP), (second_round, signal.SIGTERM)]),
        )
        command_runtime = _create_runtime(self.root, datetime(2026, 10, 7, 8, 59, 0, tzinfo=UTC))

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(request, command_runtime)

        # Assert
        self.assertCountEqual(
            (self.root / "state" / "ticks").iterdir(),
            [
                self.root / "state" / "ticks" / "20261007T090000Z.jsonl",
                self.root / "state" / "ticks" / "20261007T090500Z.jsonl",
            ],
        )


class TickWithoutAKnownModeTest(unittest.TestCase):
    def test_should_refuse_the_mode_without_entering_the_loop(self):
        # Arrange
        rows = [
            (None, "unknown mode None: --once, --dry-run or --loop"),
            ("weekly", "unknown mode 'weekly': --once, --dry-run or --loop"),
        ]
        for mode, expected_message in rows:
            with self.subTest(mode=mode):
                # Arrange
                directory = self.enterContext(tempfile.TemporaryDirectory())
                runtime = _create_runtime(Path(directory), datetime(2026, 10, 7, 9, 0, 0, tzinfo=UTC))
                request = Namespace(log_file=None, mode=mode, create_runtime=_stop_the_loop_it_entered)

                # Act
                with self.assertRaises(UsageError) as raised, contextlib.redirect_stderr(io.StringIO()):
                    COMMAND.run(request, runtime)

                # Assert
                self.assertEqual(str(raised.exception), expected_message)


def _resolve_a_forge(kind: str, name: str, **places):
    return PluginDouble(kind=kind, name=name)


def _create_quiet_runtime(root: Path) -> Runtime:
    return dataclasses.replace(
        _create_runtime(root, datetime(2026, 10, 7, 9, 0, 0, tzinfo=UTC)), resolve_plugin=_resolve_a_forge
    )


def _create_single_round_factory(runtime: Runtime):
    def create_runtime() -> Runtime:
        os.kill(os.getpid(), signal.SIGTERM)
        return runtime

    return create_runtime


class TickWithALogFileTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.saved_stdout = os.dup(STDOUT)
        self.saved_stderr = os.dup(STDERR)

    def tearDown(self):
        os.dup2(self.saved_stdout, STDOUT)
        os.dup2(self.saved_stderr, STDERR)
        os.close(self.saved_stdout)
        os.close(self.saved_stderr)

    def test_should_keep_its_log_in_the_log_file_it_is_given(self):
        # Arrange
        log_file = self.root / "state" / "logs" / "tick.log"
        request = Namespace(log_file=str(log_file), mode="once")

        # Act
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(log_file.read_text(encoding="utf-8"), "")


PROFILE_OF_THE_FIRST_RUN_FAILED = {
    "schema_version": 1,
    "ts": "2026-10-07T08:50:00Z",
    "event": "tick.action_failed",
    "action": "ProfileKeptSegment",
    "project": None,
    "wave": None,
    "task": None,
    "milestone": None,
    "branch": None,
    "order": None,
    "study": None,
    "worktree": None,
    "run": FIRST_RUN,
    "segment": 1,
    "error": "the ledger is not writable",
}


class TickOnAnEmptyMachineTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.lock = self.root / "state" / "locks" / "tick.lock"

    def test_should_apply_no_action_and_write_the_heartbeat(self):
        # Arrange
        request = Namespace(log_file=None, mode="once")

        runtime = dataclasses.replace(_create_quiet_runtime(self.root), read_monotonic=iter([100.0, 100.25]).__next__)

        # Act
        document = COMMAND.run(request, runtime)

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "mode": "once",
                "ts": "2026-10-07T09:00:00Z",
                "duration_ms": 250,
                "actions_applied": 0,
                "actions_failed": 0,
                "heartbeat": str(self.root / "state" / "tick.json"),
                "merge_commands": [],
            },
        )
        self.assertEqual(
            json.loads((self.root / "state" / "tick.json").read_text(encoding="utf-8")),
            {
                "schema_version": 1,
                "ts": "2026-10-07T09:00:00Z",
                "duration_ms": 250,
                "actions_applied": 0,
                "actions_failed": 0,
            },
        )

    def test_should_stand_down_while_another_tick_holds_the_lock(self):
        # Arrange
        request = Namespace(log_file=None, mode="once")
        self.lock.parent.mkdir(parents=True)

        # Act
        with self.lock.open("a") as held, self.assertRaises(StandingDown) as raised:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(str(raised.exception), f"another tick holds {self.lock}")

    def test_should_decide_nothing_on_a_dry_run(self):
        # Arrange
        request = Namespace(log_file=None, mode="dry-run")

        # Act
        document = COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "mode": "dry-run",
                "snapshot": {
                    "schema_version": 1,
                    "now": "2026-10-07T09:00:00Z",
                    "waves": [],
                    "projects": [],
                    "studies": [],
                    "live_study_runs": [],
                    "orders": [],
                    "live_order_runs": [],
                    "study_runs": 2,
                    "rate_limits": [],
                    "milestones": [],
                    "integration_branches": [],
                    "leftovers": [],
                    "kept_branches": [],
                },
                "decisions": [],
                "tasks_not_launched": [],
                "halted_waves": [],
                "waves_not_started": [],
                "actions_on_hold": [],
            },
        )

    def test_should_append_the_profile_of_a_kept_segment_once_over_two_ticks(self):
        # Arrange
        write_run(
            self.root / "state",
            create_run_record(FIRST_RUN, None, None),
            create_run_result(FIRST_RUN, "done", "2026-10-06T10:00:00Z"),
        )
        request = Namespace(log_file=None, mode="once")
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Act
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        [ledger_file] = (self.root / "state" / "ledger").glob("*.jsonl")
        self.assertEqual(
            list(map(json.loads, ledger_file.read_text(encoding="utf-8").splitlines())),
            [create_unread_profile(FIRST_RUN, "2026-10-07T09:00:00Z", finished_at="2026-10-06T10:00:00Z")],
        )

    def test_should_name_the_kept_segment_to_profile_on_a_dry_run(self):
        # Arrange
        write_run(
            self.root / "state",
            create_run_record(FIRST_RUN, None, None),
            create_run_result(FIRST_RUN, "done", "2026-10-06T10:00:00Z"),
        )

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(
            document["decisions"], [{"action": "ProfileKeptSegment", "run": "20261007T090000Z-b70a01", "segment": 1}]
        )

    def _keep_two_segments_the_first_on_hold(self) -> None:
        for run in (FIRST_RUN, SECOND_RUN):
            write_run(
                self.root / "state",
                create_run_record(run, None, None),
                create_run_result(run, "done", "2026-10-06T10:00:00Z"),
            )
        write_ledger(self.root, [PROFILE_OF_THE_FIRST_RUN_FAILED] * 3)

    def test_should_profile_the_other_kept_segments_while_one_is_on_hold(self):
        # Arrange
        self._keep_two_segments_the_first_on_hold()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), _create_quiet_runtime(self.root))

        # Assert
        [ledger_file] = (self.root / "state" / "ledger").glob("*.jsonl")
        self.assertEqual(
            list(map(json.loads, ledger_file.read_text(encoding="utf-8").splitlines()))[3:],
            [create_unread_profile(SECOND_RUN, "2026-10-07T09:00:00Z", finished_at="2026-10-06T10:00:00Z")],
        )

    def test_should_name_on_a_dry_run_the_kept_segment_whose_profile_is_on_hold(self):
        # Arrange
        self._keep_two_segments_the_first_on_hold()

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(document["decisions"], [{"action": "ProfileKeptSegment", "run": SECOND_RUN, "segment": 1}])
        self.assertEqual(
            document["actions_on_hold"],
            [
                {
                    "acted": f"profile kept segment on run {FIRST_RUN}, segment 1",
                    "failures": 3,
                    "error": "the ledger is not writable",
                    "next_retry": "2026-10-07T09:50:00Z",
                    "retry_requested": False,
                }
            ],
        )

    def test_should_write_no_tick_trail_on_a_dry_run(self):
        # Arrange
        request = Namespace(log_file=None, mode="dry-run")

        # Act
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual((self.root / "state" / "ticks").exists(), False)

    def test_should_report_each_round_of_the_loop_on_stderr(self):
        # Arrange
        create_round = _create_single_round_factory(
            dataclasses.replace(_create_quiet_runtime(self.root), read_monotonic=iter([100.0, 100.25]).__next__)
        )
        request = Namespace(log_file=None, mode=LOOP_MODE, create_runtime=create_round)
        reported = io.StringIO()

        # Act
        with contextlib.redirect_stderr(reported):
            document = COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(document, {"schema_version": 1, "mode": "loop", "ticks_attempted": 1})
        self.assertEqual(
            reported.getvalue(), "brigade tick: 2026-10-07T09:00:00Z: 0 actions applied, 0 failed in 250 ms\n"
        )

    def test_should_report_a_round_of_the_loop_another_tick_holds(self):
        # Arrange
        create_round = _create_single_round_factory(
            dataclasses.replace(_create_quiet_runtime(self.root), read_monotonic=iter([100.0, 100.25]).__next__)
        )
        request = Namespace(log_file=None, mode=LOOP_MODE, create_runtime=create_round)
        self.lock.parent.mkdir(parents=True)
        reported = io.StringIO()

        # Act
        with self.lock.open("a") as held, contextlib.redirect_stderr(reported):
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(reported.getvalue(), f"brigade tick: another tick holds {self.lock}\n")

    def test_should_leave_the_locks_the_heartbeat_the_sleep_the_tasks_not_launched_and_the_trail_in_the_state_directory(
        self,
    ):
        # Arrange
        request = Namespace(log_file=None, mode="once")
        state = self.root / "state"

        # Act
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertCountEqual(
            state.iterdir(),
            [
                state / "locks",
                state / "tick.json",
                state / "sleep.json",
                state / "tasks-not-launched.json",
                state / "ticks",
            ],
        )
        self.assertCountEqual((state / "locks").iterdir(), [self.lock, state / "locks" / "sleep.lock"])
        self.assertCountEqual((state / "ticks").iterdir(), [state / "ticks" / "20261007T090000Z.jsonl"])

    def test_should_write_nothing_but_the_lock_while_another_tick_holds_it(self):
        # Arrange
        request = Namespace(log_file=None, mode="once")
        self.lock.parent.mkdir(parents=True)

        # Act
        with self.lock.open("a") as held, contextlib.suppress(StandingDown):
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertCountEqual((self.root / "state").iterdir(), [self.root / "state" / "locks"])

    def test_should_write_no_heartbeat_when_the_trail_directory_cannot_be_created(self):
        # Arrange
        request = Namespace(log_file=None, mode="once")
        trails = self.root / "state" / "ticks"
        trails.parent.mkdir()
        trails.write_text("", encoding="utf-8")

        # Act
        with self.assertRaises(BrigadeError) as raised:
            COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(str(raised.exception), f"cannot write {trails}: File exists")
        self.assertEqual((self.root / "state" / "tick.json").exists(), False)

    def test_should_take_no_lock_and_write_no_heartbeat_on_a_dry_run(self):
        # Arrange
        request = Namespace(log_file=None, mode="dry-run")

        # Act
        COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual((self.root / "state" / "locks").exists(), False)
        self.assertEqual((self.root / "state" / "tick.json").exists(), False)

    def test_should_decide_while_another_tick_holds_the_lock(self):
        # Arrange
        request = Namespace(log_file=None, mode="dry-run")
        self.lock.parent.mkdir(parents=True)

        # Act
        with self.lock.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            document = COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(document["decisions"], [])

    def test_should_count_a_round_of_the_loop_another_tick_holds_and_write_no_heartbeat(self):
        # Arrange
        create_round = _create_single_round_factory(_create_quiet_runtime(self.root))
        request = Namespace(log_file=None, mode=LOOP_MODE, create_runtime=create_round)
        self.lock.parent.mkdir(parents=True)

        # Act
        with self.lock.open("a") as held, contextlib.redirect_stderr(io.StringIO()):
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            document = COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(document, {"schema_version": 1, "mode": "loop", "ticks_attempted": 1})
        self.assertEqual((self.root / "state" / "tick.json").exists(), False)

    def test_should_report_a_failed_round_of_the_loop_and_count_it(self):
        # Arrange
        (self.root / "state").write_text("", encoding="utf-8")
        create_round = _create_single_round_factory(_create_quiet_runtime(self.root))
        request = Namespace(log_file=None, mode=LOOP_MODE, create_runtime=create_round)
        reported = io.StringIO()

        # Act
        with contextlib.redirect_stderr(reported):
            document = COMMAND.run(request, _create_quiet_runtime(self.root))

        # Assert
        self.assertEqual(document, {"schema_version": 1, "mode": "loop", "ticks_attempted": 1})
        self.assertEqual(
            reported.getvalue(), f"brigade tick: cannot write {self.root / 'state' / 'locks'}: Not a directory\n"
        )


ASLEEP = SleepRecord(
    sleep=Sleep(since="2026-10-07T06:00:00Z", count=3, reason="nothing_left"),
    ticks_with_nothing_left=3,
    ticks_at_rest=3,
    last_full_tick="2026-10-07T06:00:00Z",
)


class TickAsleepTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = _create_quiet_runtime(self.root)
        self.request = Namespace(log_file=None, mode="once")

    def _write_record(self, record: SleepRecord) -> None:
        write_json_atomically(self.runtime.paths.sleep_record_file, record.to_document())

    def _read_record(self) -> SleepRecord:
        return read_sleep_record(self.runtime.paths.sleep_record_file)

    def test_should_fall_asleep_after_three_ticks_with_nothing_left_and_not_after_two(self):
        # Arrange
        COMMAND.run(self.request, self.runtime)
        COMMAND.run(self.request, self.runtime)
        after_two = self._read_record()

        # Act
        COMMAND.run(self.request, self.runtime)

        # Assert
        self.assertEqual(after_two.sleep, None)
        self.assertEqual(self._read_record().sleep, Sleep(since="2026-10-07T09:00:00Z", count=3, reason="nothing_left"))

    def test_should_run_the_watch_in_place_of_a_full_tick(self):
        # Arrange
        self._write_record(ASLEEP)

        # Act
        document = COMMAND.run(self.request, self.runtime)

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "mode": "watch",
                "ts": "2026-10-07T09:00:00Z",
                "asleep_since": "2026-10-07T06:00:00Z",
            },
        )
        self.assertEqual(self._read_record().last_watch, "2026-10-07T09:00:00Z")
        self.assertEqual(self.runtime.paths.heartbeat_file.exists(), False)

    def test_should_run_a_full_tick_in_place_of_the_watch_once_a_registered_tool_is_gone(self):
        # Arrange
        self._write_record(ASLEEP)
        write_machine_configuration(self.runtime.paths, '[tools]\nnode = "/nonexistent/node"\n')

        # Act
        with contextlib.redirect_stderr(io.StringIO()) as log:
            document = COMMAND.run(self.request, self.runtime)

        # Assert
        self.assertEqual(document["mode"], "once")
        self.assertEqual(
            log.getvalue(), "brigade tick: node is not found at /nonexistent/node: the PATH is used in its place\n"
        )

    def test_should_run_the_watch_at_a_round_of_the_loop(self):
        # Arrange
        self._write_record(ASLEEP)
        request = Namespace(log_file=None, mode=LOOP_MODE, create_runtime=_create_single_round_factory(self.runtime))
        reported = io.StringIO()

        # Act
        with contextlib.redirect_stderr(reported):
            COMMAND.run(request, self.runtime)

        # Assert
        self.assertEqual(
            reported.getvalue(),
            "brigade tick: 2026-10-07T09:00:00Z: asleep since 2026-10-07T06:00:00Z, nothing woke the tick\n",
        )

    def test_should_run_a_full_tick_at_the_firing_whose_watch_wakes_it(self):
        # Arrange
        self._write_record(dataclasses.replace(ASLEEP, last_full_tick="2026-10-06T09:00:00Z"))

        # Act
        document = COMMAND.run(self.request, self.runtime)

        # Assert
        self.assertEqual(document["mode"], "once")
        self.assertEqual(self._read_record().last_full_tick, "2026-10-07T09:00:00Z")

    def test_should_leave_the_tick_asleep_after_the_full_tick_of_the_day_ending_with_nothing_left(self):
        # Arrange
        self._write_record(dataclasses.replace(ASLEEP, last_full_tick="2026-10-06T09:00:00Z"))

        # Act
        COMMAND.run(self.request, self.runtime)

        # Assert
        self.assertEqual(self._read_record().sleep, Sleep(since="2026-10-07T09:00:00Z", count=1, reason="nothing_left"))


class TickTextTest(unittest.TestCase):
    def test_should_render_each_mode(self):
        # Arrange
        rows = [
            (
                "once",
                {
                    "mode": "once",
                    "ts": "2026-10-07T09:00:00Z",
                    "duration_ms": 250,
                    "actions_applied": 2,
                    "actions_failed": 1,
                    "merge_commands": [],
                },
                "tick 2026-10-07T09:00:00Z: 2 actions applied, 1 failed in 250 ms",
            ),
            (
                "once, naming a merge the user runs",
                {
                    "mode": "once",
                    "ts": "2026-10-07T09:00:00Z",
                    "duration_ms": 250,
                    "actions_applied": 0,
                    "actions_failed": 0,
                    "merge_commands": ["git -C /srv/shop merge integration/cart"],
                },
                (
                    "tick 2026-10-07T09:00:00Z: 0 actions applied, 0 failed in 250 ms\n"
                    "to merge: git -C /srv/shop merge integration/cart"
                ),
            ),
            (
                "a watch",
                {"mode": "watch", "ts": "2026-10-07T09:00:00Z", "asleep_since": "2026-10-07T06:00:00Z"},
                "watch 2026-10-07T09:00:00Z: asleep since 2026-10-07T06:00:00Z, nothing woke the tick",
            ),
            ("a loop", {"mode": "loop", "ticks_attempted": 3}, "tick --loop: 3 ticks attempted"),
            (
                "a dry run planning nothing",
                {
                    "mode": "dry-run",
                    "snapshot": {"schema_version": 1, "now": "2026-10-07T09:00:00Z"},
                    "decisions": [],
                    "tasks_not_launched": [],
                    "halted_waves": [],
                    "waves_not_started": [],
                    "actions_on_hold": [],
                },
                "snapshot\n  now  2026-10-07T09:00:00Z\ndecisions\n  no action",
            ),
            (
                "a dry run of an empty machine",
                {
                    "mode": "dry-run",
                    "snapshot": {
                        "schema_version": 1,
                        "now": "2026-10-07T09:00:00Z",
                        "waves": [],
                        "projects": [],
                        "studies": [],
                        "live_study_runs": [],
                        "study_runs": 2,
                        "rate_limits": [],
                        "milestones": [],
                    },
                    "decisions": [],
                    "tasks_not_launched": [],
                    "halted_waves": [],
                    "waves_not_started": [],
                    "actions_on_hold": [],
                },
                (
                    "snapshot\n  now  2026-10-07T09:00:00Z\n  waves  []\n  projects  []\n  studies  []"
                    "\n  live_study_runs  []\n  study_runs  2\n  rate_limits  []"
                    "\n  milestones  []\ndecisions\n  no action"
                ),
            ),
            (
                "a dry run planning an action",
                {
                    "mode": "dry-run",
                    "snapshot": {},
                    "decisions": [{"wave": "tidepool_w16"}],
                    "tasks_not_launched": [],
                    "halted_waves": [],
                    "waves_not_started": [],
                    "actions_on_hold": [],
                },
                "snapshot\ndecisions\n  {'wave': 'tidepool_w16'}",
            ),
            (
                "a dry run naming what waits",
                {
                    "mode": "dry-run",
                    "snapshot": {},
                    "decisions": [],
                    "tasks_not_launched": [{"wave": "tidepool_w16", "task": "T8", "cause": "after T7"}],
                    "halted_waves": [
                        {
                            "wave": "tidepool_w15",
                            "halt": "wave tidepool_w15 blocked until 2026-10-19T13:00:00Z: quota",
                        }
                    ],
                    "waves_not_started": [
                        {"project": "tidepool", "milestone": "M4", "cause": "the branch of M4 is cut in this round"}
                    ],
                    "actions_on_hold": [
                        {
                            "acted": "launch task on project tidepool, wave tidepool_w16, task T9",
                            "failures": 4,
                            "error": "git worktree add exited 128",
                            "next_retry": "2026-10-19T09:50:00Z",
                            "retry_requested": False,
                        },
                        {
                            "acted": "collect review threads on project tidepool",
                            "failures": 3,
                            "error": "gh: HTTP 502",
                            "next_retry": "2026-10-19T09:55:00Z",
                            "retry_requested": True,
                        },
                    ],
                },
                (
                    "snapshot\ndecisions\n  no action"
                    "\ntasks not launched\n  tidepool_w16 T8  after T7"
                    "\nhalted waves\n  wave tidepool_w15 blocked until 2026-10-19T13:00:00Z: quota"
                    "\nwaves not started\n  @PROJECT.tidepool M4  the branch of M4 is cut in this round"
                    "\nactions on hold"
                    "\n  launch task on project tidepool, wave tidepool_w16, task T9  failed 4 times in a row,"
                    " tried again at 2026-10-19T09:50:00Z: git worktree add exited 128"
                    "\n  collect review threads on project tidepool  failed 3 times in a row,"
                    " tried again at the next tick, as asked: gh: HTTP 502"
                ),
            ),
        ]
        for case, document, expected_text in rows:
            with self.subTest(case=case):
                # Act
                text = COMMAND.render_text(document)

                # Assert
                self.assertEqual(text, expected_text)


class TickExitCodeTest(unittest.TestCase):
    def test_should_succeed(self):
        # Act
        exit_code = COMMAND.decide_exit_code({"mode": "once"})

        # Assert
        self.assertEqual(exit_code, 0)


class TickRequestTest(unittest.TestCase):
    def test_should_take_the_options_as_the_request(self):
        # Arrange
        options = Namespace(log_file=None, mode="once")

        # Act
        request = COMMAND.read_request(options)

        # Assert
        self.assertIs(request, options)


WAVE = "tidepool_w16"
WAVE_BRANCH = "integration/M4"
WAVE_HEAD = "8885daa"
MAIN_HEAD = "4c1d2e0"
TASK_TO_DELIVER = (("TITLE", "Tide table"), ("TYPE", "feat"), ("MILESTONE", "@MILESTONE.M4"), ("STATUS", "todo"))
TASK_DELIVERED = (
    ("TITLE", "Tide table"),
    ("TYPE", "feat"),
    ("MILESTONE", "@MILESTONE.M4"),
    ("STATUS", "implemented"),
    ("DELIVERED_BY", "42"),
)
MILESTONE_M4 = (("STATUS", "active"), ("TITLE", "Tides"))
CUT_OF_M4 = {
    "schema_version": 1,
    "ts": "2026-10-18T09:30:00Z",
    "event": "milestone.branch_cut",
    "project": "tidepool",
    "milestone": "M4",
    "branch": "integration/tides",
    "login": "tidepool-cli",
}
CUT_OF_M4_ON_THE_WAVE_BRANCH = {**CUT_OF_M4, "branch": WAVE_BRANCH}
MAIN_CHECKOUT_ALONE = f"worktree /srv/tidepool\0HEAD {MAIN_HEAD}\0branch refs/heads/main\0\0"
MACHINE_OUTPUTS = {
    ("git", "rev-parse", "--verify"): f"{WAVE_HEAD}\n",
    ("git", "cat-file", "-p"): ".brigade/worktrees/\n",
    ("git", "worktree", "add"): "",
    ("git", "worktree", "list"): MAIN_CHECKOUT_ALONE,
    ("git", "worktree", "remove"): "",
    ("git", "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads"): "",
    ("git", "branch", "--quiet", "-D"): "",
    ("git", "merge-base"): "",
    ("git", "rev-list"): "",
    ("git", "cherry"): "",
    ("git", "fetch"): "",
    ("git", "ls-remote"): "",
    ("git", "diff"): "",
    ("git", "status", "--porcelain", "--untracked-files=no"): "",
    ("awawa", "status", "TASK", "--where", "STATUS==implemented"): '{"entities": []}',
    ("awawa", "refs"): '{"incoming": []}',
    ("awawa", "fmt"): "",
    ("awawa", "lint"): "",
    ("git", "add"): "",
    ("awawa", "diff"): '{"added": [], "changed": [], "removed": []}',
}
MACHINE_ANSWERS = {prefix: ProcessAnswer(stdout=stdout) for prefix, stdout in MACHINE_OUTPUTS.items()}
WAVE_TREE_HOLDING_T7_IMPLEMENTED_OUTPUTS = {
    ("awawa", "status", "TASK", "--where", "STATUS==implemented"): '{"entities": [{"type": "TASK", "name": "T7"}]}',
}
WAVE_STARTED = {
    "schema_version": 2,
    "ts": "2026-10-18T09:00:00Z",
    "event": "wave.started",
    "wave": "tidepool_w16",
    "project": "tidepool",
    "branch": "integration/M4",
    "tasks": ["T7"],
}
WAVE_REPORTED = {
    "schema_version": 1,
    "ts": "2026-10-18T12:00:00Z",
    "event": "wave.reported",
    "wave": "tidepool_w16",
    "run": None,
}
TASK_PR_OPENED = {
    "schema_version": 1,
    "ts": "2026-10-18T11:00:00Z",
    "event": "task.pr_opened",
    "project": "tidepool",
    "task": "T7",
    "wave": "tidepool_w16",
    "branch": "feature/T7-tide-table",
    "pr": 42,
    "login": "tidepool-bot",
}
TASK_PR_OPENED_IN_AN_EARLIER_WAVE = {
    "schema_version": 1,
    "ts": "2026-10-17T11:00:00Z",
    "event": "task.pr_opened",
    "project": "tidepool",
    "task": "T7",
    "wave": "tidepool_w15",
    "branch": "feature/T7-old-title",
    "pr": 42,
    "login": "earlier-bot",
}
BLOCKING_QUESTION_OUTPUTS = {
    ("awawa", "refs"): json.dumps(
        {
            "incoming": [
                {"from": {"type": "OPEN_QUESTION", "name": "Undecided", "status": "open"}, "field_path": ["BLOCKS"]}
            ]
        }
    ),
    ("awawa", "show", "OPEN_QUESTION"): json.dumps(
        {
            "fields": [
                {
                    "name": "FIELD",
                    "atoms": ["BLOCKS", "reference"],
                    "fields": [{"name": "CONVERSE", "atoms": ["BLOCKED_BY"], "fields": []}],
                }
            ]
        }
    ),
}
NO_PULL_REQUEST = None
OPEN_PULL_REQUEST = {
    "number": 42,
    "state": "open",
    "checks": [{"name": "ci", "conclusion": "pass"}],
    "review": None,
    "behind": False,
    "head": "8885daa",
    "base": "integration/M4",
    "updated_at": "2026-10-18T11:00:00Z",
}
MERGED_PULL_REQUEST = {**OPEN_PULL_REQUEST, "state": "merged"}
TASK_PREFLIGHTED_AT_THE_HEAD = {
    "schema_version": 2,
    "ts": "2026-10-18T11:30:00Z",
    "event": "task.preflighted",
    "project": "tidepool",
    "wave": "tidepool_w16",
    "task": "T7",
    "pr": 42,
    "head": "8885daa",
    "checks": [],
}
NO_DETAILS_ASKED = None
PULL_REQUEST_FAILING_TWO_CHECKS = {
    **OPEN_PULL_REQUEST,
    "checks": [{"name": "ci", "conclusion": "failure"}, {"name": "coverage", "conclusion": "failure"}],
}
TASK_PREFLIGHTED_ON_FAILING_CHECKS = {
    **TASK_PREFLIGHTED_AT_THE_HEAD,
    "checks": [{"name": "checks", "result": "fail", "findings": ["ci: failure", "coverage: failure"]}],
}
TASK_PREFLIGHTED_ON_FAILING_CHECKS_AND_PRIVACY = {
    **TASK_PREFLIGHTED_AT_THE_HEAD,
    "checks": [
        {"name": "checks", "result": "fail", "findings": ["ci: failure", "coverage: failure"]},
        {"name": "privacy", "result": "fail", "findings": ["src/cart.py:12: an e-mail address"]},
    ],
}
PULL_REQUEST_DETAILS = {
    "head": "feature/T7-tide-table",
    "head_sha": "8885daa",
    "checks": [{"name": "ci", "conclusion": "success"}],
    "body": "Delivers @TASK.T7.",
}
PAUSED_ON_THE_QUOTA_UNTIL_08 = {
    "schema_version": 1,
    "ts": "2026-10-19T07:30:00Z",
    "event": "wave.blocked",
    "wave": "tidepool_w16",
    "reason": "quota",
    "resume_at": "2026-10-19T08:00:00Z",
}
FORGE_ACCOUNT_UNAVAILABLE = {
    "schema_version": 1,
    "ts": "2026-10-19T08:00:00Z",
    "event": "forge_account.unavailable",
    "login": "octo-bot",
    "key": "build",
}
PAUSED_ON_THE_FORGE_ACCOUNT = {
    "schema_version": 1,
    "ts": "2026-10-19T08:10:00Z",
    "event": "wave.parked",
    "wave": "tidepool_w16",
    "reason": "forge_account",
}
RESUMED_FROM_THE_FORGE_ACCOUNT = {
    "schema_version": 1,
    "ts": "2026-10-19T08:20:00Z",
    "event": "wave.resumed",
    "wave": "tidepool_w16",
    "reason": "forge_account",
}
RUN_FINISHED_ON_THE_CLIENT_LOGIN = {
    **create_run_result(FIRST_RUN, "failed", "2026-10-19T08:50:00Z"),
    "wave": "tidepool_w16",
    "task": "T7",
    "error_class": "authentication",
    "message": "Failed to authenticate: this login reached its time limit and cannot be renewed.",
}
PAUSED_ON_THE_CLIENT_LOGIN = {
    "schema_version": 1,
    "ts": "2026-10-19T08:55:00Z",
    "event": "wave.parked",
    "wave": "tidepool_w16",
    "reason": "client_login",
}
RESUMED_FROM_THE_CLIENT_LOGIN = {
    "schema_version": 1,
    "ts": "2026-10-19T08:58:00Z",
    "event": "wave.resumed",
    "wave": "tidepool_w16",
    "reason": "client_login",
}
REVIEW_RUN_FAILED_WITHOUT_A_VERDICT = {
    **create_run_result(FIRST_RUN, "failed", "2026-10-18T11:40:00Z"),
    "procedure": "review-pr",
    "slot": "review",
    "role": "reviewer",
    "wave": "tidepool_w16",
    "task": "T7",
    "error_class": "execution",
    "message": "the client exited before the verdict",
}
PAUSED_TRIAGE = (
    ("SLOT", "triage"),
    ("OUTPUT", "entity:PATTERN"),
    ("ANSWER", "PATTERN"),
    ("STATUS", "paused"),
)
PAUSED_SCAN = (("SLOT", "none"), ("OUTPUT", "inbox"), ("ANSWER", "ANSWER"), ("STATUS", "paused"))
PAUSED_BUILT_IN_STUDIES = {
    "triage": PAUSED_TRIAGE,
    "mine_transcripts": PAUSED_TRIAGE,
    "corpus_lint_tidepool": PAUSED_SCAN,
    "corpus_fmt_tidepool": PAUSED_SCAN,
    "stale_branches_tidepool": PAUSED_SCAN,
    "worktrees_tidepool": PAUSED_SCAN,
    "corpus_lint_oak": PAUSED_SCAN,
    "corpus_fmt_oak": PAUSED_SCAN,
    "stale_branches_oak": PAUSED_SCAN,
    "worktrees_oak": PAUSED_SCAN,
    "corpus_lint_elm": PAUSED_SCAN,
    "corpus_fmt_elm": PAUSED_SCAN,
    "stale_branches_elm": PAUSED_SCAN,
    "worktrees_elm": PAUSED_SCAN,
}
HEALTH_STUDY = (
    ("TITLE", "the health of the machine"),
    ("COLLECTOR", "runs-list"),
    ("SLOT", "report"),
    ("EVERY", "daily@06:00"),
    ("OUTPUT", "file:/home/user/health.md"),
    ("ANSWER", "ANSWER"),
    ("STATUS", "active"),
)


def _record_task_state(state: str) -> dict:
    return {
        "schema_version": 1,
        "ts": "2026-10-18T10:00:00Z",
        "event": "task.state",
        "wave": "tidepool_w16",
        "task": "T7",
        "state": state,
    }


class CheckLogsReaderDouble:
    def __init__(self, tails: dict | None):
        self.tails = tails

    def read_check_logs(self, request: dict) -> dict:
        return {"schema_version": 1, "logs": [{"name": name, "tail": self.tails[name]} for name in request["checks"]]}


def create_forge(found: dict | None, details: dict | None, tails: dict | None = None) -> ForgeDouble:
    return ForgeDouble(
        {
            "find_pull_request": lambda request: {"schema_version": 1, "pull_request": found},
            "read_pull_request": lambda request: {"schema_version": 1, "pull_request": details},
            "read_check_logs": CheckLogsReaderDouble(tails).read_check_logs,
            "list_check_runs": lambda request: {"schema_version": 1, "check_runs": []},
            "list_review_threads": lambda request: {"schema_version": 1, "threads": []},
            "list_pull_requests": lambda request: {"schema_version": 1, "pull_requests": []},
        }
    )


NO_TOKEN_GIVEN = None
TOKEN_OF_THE_CLI = {"GH_TOKEN": "t0k3n"}
ACCOUNT_OF_THE_CLI = {"schema_version": 1, "login": "tidepool-cli"}
REFUSED_ACCOUNT = {"schema_version": 1, "login": None, "refused": True}


def create_account_forge(environment: dict | None, account: dict) -> ForgeDouble:
    return ForgeDouble(
        {
            "read_login_environment": lambda request: {"schema_version": 1, "environment": environment},
            "describe_account": lambda request: account,
            "find_pull_request": lambda request: {"schema_version": 1, "pull_request": None},
            "list_check_runs": lambda request: {"schema_version": 1, "check_runs": []},
            "list_review_threads": lambda request: {"schema_version": 1, "threads": []},
            "list_pull_requests": lambda request: {"schema_version": 1, "pull_requests": []},
        }
    )


class SpawnReadingTheLedgerDouble:
    def __init__(self, ledger: Path):
        self.ledger = ledger
        self.last_events_at_spawn = []

    def spawn(self, request):
        self.last_events_at_spawn.append(json.loads(self.ledger.read_text(encoding="utf-8").splitlines()[-1]))
        return SpawnedProcessDouble(pid=os.getpid())


class SpawnRecorderDouble:
    def __init__(self):
        self.argvs = []
        self.cwds = []

    def spawn(self, request):
        self.argvs.append(request.argv[2:])
        self.cwds.append(request.cwd)
        return SpawnedProcessDouble(pid=os.getpid())


FALLBACK_BINDING_EVERY_LEVEL = (
    '[fallback]\nclient = "fake"\n[fallback.reasoning]\n'
    'light = { model = "ministral", effort = "medium" }\n'
    'standard = { model = "devstral", effort = "high" }\n'
    'deep = { model = "magistral", effort = "high" }\n'
)
CLIENT_CUT_ON_A_RATE_LIMIT = {
    **create_run_result(SECOND_RUN, "failed", "2026-10-19T08:30:00Z"),
    "client": "double",
    "error_class": "rate_limit",
    "reset": {"hour": "15:00", "timezone": "UTC"},
}


def serve_from_the_fallback(root: Path, events: list) -> None:
    configuration = root / "config" / "config.toml"
    configuration.write_text(configuration.read_text(encoding="utf-8") + FALLBACK_BINDING_EVERY_LEVEL, encoding="utf-8")
    write_ledger(root, [*events, CLIENT_CUT_ON_A_RATE_LIMIT])


class TickApplyingTheActionsOfAWaveTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CONFIGURATION_OF_A_TWO_DAY_STALL, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.spawn = SpawnRecorderDouble()

    def _create_runtime(
        self,
        task: tuple,
        forge: ForgeDouble,
        recipes: dict | None = None,
        failures: dict | None = None,
        requests: tuple = (),
    ) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": task},
            "REQUEST": dict(requests),
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, **(recipes or {})}, failures),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def _read_events(self) -> list[dict]:
        return list(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_launch_the_build_run_of_a_task_ready_to_start(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["actions_applied"], 3)
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T7.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_the_build_run_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        (self.root / "config" / "config.toml").write_text(
            CONFIGURATION_OF_A_TWO_DAY_STALL
            + '[fallback]\nclient = "fake"\n[fallback.reasoning]\nstandard = { model = "devstral", effort = "high" }\n',
            encoding="utf-8",
        )
        cut_on_the_rate_limit = {
            **create_run_result(SECOND_RUN, "failed", "2026-10-19T08:30:00Z"),
            "client": "double",
            "error_class": "rate_limit",
            "reset": {"hour": "15:00", "timezone": "UTC"},
        }
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, cut_on_the_rate_limit, WAVE_STARTED])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T7.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def _launch_on_the_fallback_in(self, state: str) -> list[tuple]:
        self.worktree.mkdir(parents=True)
        serve_from_the_fallback(
            self.root, [WAVE_STARTED, TASK_PR_OPENED, TASK_PREFLIGHTED_AT_THE_HEAD, _record_task_state(state)]
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, NO_DETAILS_ASKED))
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)
        return self.spawn.argvs

    def test_should_launch_the_check_repair_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        serve_from_the_fallback(
            self.root,
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                WAVE_STARTED,
                TASK_PR_OPENED,
                TASK_PREFLIGHTED_ON_FAILING_CHECKS_AND_PRIVACY,
                _record_task_state("pr_open"),
            ],
        )
        tails = {"ci": "FAIL test_cart\nexit 1", "coverage": None}
        runtime = self._create_runtime(
            TASK_DELIVERED, create_forge(PULL_REQUEST_FAILING_TWO_CHECKS, NO_DETAILS_ASKED, tails)
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T7-checks.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_launch_the_review_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        state = "verifying"

        # Act
        argvs = self._launch_on_the_fallback_in(state)

        # Assert
        self.assertEqual(
            argvs,
            [
                (
                    "run",
                    "start",
                    "review-pr",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "review",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_launch_the_remediation_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        state = "changes_requested"

        # Act
        argvs = self._launch_on_the_fallback_in(state)

        # Assert
        self.assertEqual(
            argvs,
            [
                (
                    "run",
                    "start",
                    "remediate-pr",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "remediate",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_record_the_task_running_before_its_build_run_is_spawned(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [WAVE_STARTED])
        self.spawn = SpawnReadingTheLedgerDouble(self.root / "state" / "ledger" / "2026-10.jsonl")
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.last_events_at_spawn,
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                }
            ],
        )

    def test_should_record_a_failed_setup_as_a_failed_action_and_count_it_in_the_heartbeat(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED])
        worktree = self.repository / ".brigade" / "worktrees" / "T7"
        setup_recipe = create_recipe_outputs(worktree, {"setup": (("make", "deps"),)})
        failing_make = {("make", "deps"): CommandFailed(("make", "deps"), 2, "No rule to make target 'deps'.")}
        runtime = self._create_runtime(
            TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED), setup_recipe, failing_make
        )

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["actions_failed"], 1)
        self.assertEqual(
            json.loads((self.root / "state" / "tick.json").read_text(encoding="utf-8"))["actions_failed"], 1
        )
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "parked",
                    "reason": "setup failed",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "tick.action_failed",
                    "action": "LaunchTask",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "milestone": None,
                    "branch": None,
                    "order": None,
                    "study": None,
                    "worktree": None,
                    "run": None,
                    "segment": None,
                    "error": "the setup of @TASK.T7 failed: make deps exited 2: No rule to make target 'deps'.",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )

    def test_should_resume_the_run_of_a_task_paused_on_the_quota(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        stopped_run = {
            **create_run_record(FIRST_RUN, WAVE, "T7"),
            "procedure_path": "build-task",
            "project": "tidepool",
            "cwd": str(self.worktree),
        }
        write_run(self.root / "state", stopped_run, create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"))
        finished = {**create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"), "wave": WAVE, "task": "T7"}
        write_ledger(
            self.root, [WAVE_STARTED, _record_task_state("running"), finished, _record_task_state("blocked:quota")]
        )
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    FIRST_RUN,
                    "--resume",
                )
            ],
        )

    def test_should_record_the_task_running_before_its_paused_run_is_resumed(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        stopped_run = {
            **create_run_record(FIRST_RUN, WAVE, "T7"),
            "procedure_path": "build-task",
            "project": "tidepool",
            "cwd": str(self.worktree),
        }
        write_run(self.root / "state", stopped_run, create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"))
        finished = {**create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"), "wave": WAVE, "task": "T7"}
        write_ledger(
            self.root, [WAVE_STARTED, _record_task_state("running"), finished, _record_task_state("blocked:quota")]
        )
        self.spawn = SpawnReadingTheLedgerDouble(self.root / "state" / "ledger" / "2026-10.jsonl")
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.last_events_at_spawn,
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                    "reason": "resumed after the quota reset",
                }
            ],
        )

    def test_should_record_the_merge_of_the_pull_request_of_a_running_task(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running")])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(MERGED_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )

    def test_should_record_the_merge_of_the_pull_request_of_a_queued_task_the_wave_tree_holds_implemented(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("queued")])
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_DELIVERED},
        }
        runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, **WAVE_TREE_HOLDING_T7_IMPLEMENTED_OUTPUTS}),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, create_forge(MERGED_PULL_REQUEST, NO_DETAILS_ASKED)),
                self.root,
            ),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "queued",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )

    def test_should_hold_for_verification_a_pull_request_passing_its_preflight(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "pr_open",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [
                        {
                            "name": "ancestry",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "checks",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "corpus",
                            "result": "ok",
                            "findings": [],
                            "commands": [
                                {"command": "awawa fmt --check .", "exit_code": 0},
                                {"command": "awawa lint --strict .", "exit_code": 0},
                            ],
                        },
                        {
                            "name": "promotion",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "untouched_files",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "privacy",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "body",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "size",
                            "result": "info",
                            "findings": ["0 files", "0 lines", "0 packages", "0 layers"],
                        },
                    ],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
            ],
        )

    def test_should_carry_onto_the_wave_the_opening_of_the_pull_request_an_earlier_wave_of_its_task_opened(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED_IN_AN_EARLIER_WAVE])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events()[3],
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "task.pr_opened",
                "project": "tidepool",
                "task": "T7",
                "wave": "tidepool_w16",
                "branch": "feature/T7-old-title",
                "pr": 42,
                "login": "earlier-bot",
            },
        )

    def test_should_preflight_on_its_wave_a_pull_request_an_earlier_wave_of_its_task_opened(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED_IN_AN_EARLIER_WAVE])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_events()[4]["event"], "task.preflighted")
        self.assertEqual(self._read_events()[4]["wave"], "tidepool_w16")

    def test_should_leave_a_task_waiting_when_the_opening_of_another_wave_is_not_of_its_pull_request(self):
        for case, opening in [
            ("of another pull request", {**TASK_PR_OPENED_IN_AN_EARLIER_WAVE, "pr": 41}),
            ("of another project", {**TASK_PR_OPENED_IN_AN_EARLIER_WAVE, "project": "harbour"}),
        ]:
            with self.subTest(case=case):
                # Arrange
                ledger = [WAVE_STARTED, _record_task_state("pr_open"), opening]
                write_ledger(self.root, ledger)
                runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

                # Act
                COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

                # Assert
                self.assertEqual(self._read_events(), ledger)

    def test_should_not_carry_an_opening_onto_a_wave_already_holding_its_own(self):
        # Arrange
        write_ledger(
            self.root,
            [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED_IN_AN_EARLIER_WAVE, TASK_PR_OPENED],
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_events()[4]["event"], "task.preflighted")

    def test_should_record_the_findings_of_the_preflight_in_the_ledger(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, PULL_REQUEST_DETAILS))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "pr_open",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [
                        {
                            "name": "ancestry",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "checks",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "corpus",
                            "result": "ok",
                            "findings": [],
                            "commands": [
                                {"command": "awawa fmt --check .", "exit_code": 0},
                                {"command": "awawa lint --strict .", "exit_code": 0},
                            ],
                        },
                        {
                            "name": "promotion",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "untouched_files",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "privacy",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "body",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "size",
                            "result": "info",
                            "findings": ["0 files", "0 lines", "0 packages", "0 layers"],
                        },
                    ],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
            ],
        )

    def test_should_launch_the_procedure_the_key_build_of_procedures_names_in_place_of_build_task(self):
        # Arrange
        deliver = self.root / "deliver.md"
        deliver.write_text("---\ncapabilities: read\n---\nDeliver the task.\n", encoding="utf-8")
        (self.root / "config" / "config.toml").write_text(
            f'{CLIENT_AND_DOCUMENT_CONFIGURATION}[procedures]\nbuild = "{deliver}"\n', encoding="utf-8"
        )
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    f"{self.root}/deliver.md",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    f"{self.root}/tidepool/.brigade/worktrees/T7",
                    "--project",
                    "tidepool",
                    "--brief",
                    f"{self.root}/state/briefs/tidepool_w16-T7.md",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_the_verification_of_a_task_in_verifying(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root, [WAVE_STARTED, TASK_PR_OPENED, TASK_PREFLIGHTED_AT_THE_HEAD, _record_task_state("verifying")]
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "review-pr",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "review",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_the_review_again_on_the_head_whose_review_run_failed_without_a_verdict(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                TASK_PR_OPENED,
                TASK_PREFLIGHTED_AT_THE_HEAD,
                _record_task_state("verifying"),
                REVIEW_RUN_FAILED_WITHOUT_A_VERDICT,
            ],
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "review-pr",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "review",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_the_remediation_of_a_task_in_changes_requested_and_record_it_in_fixing(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [WAVE_STARTED, TASK_PR_OPENED, TASK_PREFLIGHTED_AT_THE_HEAD, _record_task_state("changes_requested")],
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "remediate-pr",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "remediate",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "changes_requested",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "fixing",
                },
            ],
        )

    def test_should_ask_the_forge_for_the_last_200_lines_of_the_log_of_each_failing_check(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [WAVE_STARTED, TASK_PR_OPENED, TASK_PREFLIGHTED_ON_FAILING_CHECKS, _record_task_state("pr_open")],
        )
        forge = create_forge(PULL_REQUEST_FAILING_TWO_CHECKS, NO_DETAILS_ASKED, {"ci": None, "coverage": None})
        runtime = self._create_runtime(TASK_DELIVERED, forge)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            forge.list_requests("read_check_logs"),
            [
                {
                    "schema_version": 1,
                    "repository": f"{self.root}/tidepool",
                    "number": 42,
                    "checks": ["ci", "coverage"],
                    "lines": 200,
                    "environment": {},
                }
            ],
        )

    def test_should_launch_the_check_repair_with_the_logs_and_the_other_findings_and_record_it_in_fixing(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                WAVE_STARTED,
                TASK_PR_OPENED,
                TASK_PREFLIGHTED_ON_FAILING_CHECKS_AND_PRIVACY,
                _record_task_state("pr_open"),
            ],
        )
        tails = {"ci": "FAIL test_cart\nexit 1", "coverage": None}
        runtime = self._create_runtime(
            TASK_DELIVERED, create_forge(PULL_REQUEST_FAILING_TWO_CHECKS, NO_DETAILS_ASKED, tails)
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        brief = self.root / "state" / "briefs" / "tidepool_w16-T7-checks.md"
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(brief),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )
        self.assertEqual(
            brief.read_text(),
            "Repair the failing checks of the pull request #42, which delivers @TASK.T7 of @PROJECT.tidepool,"
            " in the wave tidepool_w16.\n"
            "\n"
            "- Base branch: integration/M4.\n"
            f"- Worktree: {self.worktree}, on the branch feature/T7-tide-table.\n"
            "\n"
            "The tail of the log of each failing check:\n"
            "\n"
            "## ci\n"
            "\n"
            "```\n"
            "FAIL test_cart\n"
            "exit 1\n"
            "```\n"
            "\n"
            "## coverage\n"
            "\n"
            "The forge keeps no log of this check.\n"
            "\n"
            "The other findings of the preflight of the same head:\n"
            "\n"
            "## privacy\n"
            "\n"
            "- src/cart.py:12: an e-mail address\n"
            "\n"
            "The coverage check failed: remove each uncovered line, then write it again from a test that demands it,"
            " seen failing first; never write a test after the code it covers.\n",
        )
        self.assertEqual(
            self._read_events(),
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [
                        {
                            "name": "checks",
                            "result": "fail",
                            "findings": ["ci: failure", "coverage: failure"],
                        },
                        {
                            "name": "privacy",
                            "result": "fail",
                            "findings": ["src/cart.py:12: an e-mail address"],
                        },
                    ],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "pr_open",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "fixing",
                },
            ],
        )

    def test_should_record_the_verdict_passed_at_the_head_of_the_pull_request(self):
        # Arrange
        verdict = {
            "schema_version": 1,
            "ts": "2026-10-18T12:00:00Z",
            "event": "task.verdict",
            "project": "tidepool",
            "wave": "tidepool_w16",
            "task": "T7",
            "pr": 42,
            "head": "8885daa",
            "verdict": "pass",
            "findings": [],
            "login": None,
        }
        write_ledger(
            self.root,
            [WAVE_STARTED, TASK_PR_OPENED, TASK_PREFLIGHTED_AT_THE_HEAD, _record_task_state("verifying"), verdict],
        )
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T12:00:00Z",
                    "event": "task.verdict",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "verdict": "pass",
                    "findings": [],
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verified",
                },
            ],
        )

    def test_should_park_a_queued_task_a_live_blocker_cites(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("queued")])
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, **BLOCKING_QUESTION_OUTPUTS}),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)),
                self.root,
            ),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "queued",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.parked",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "reason": "blocked",
                    "blockers": ["OPEN_QUESTION.Undecided"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )

    def test_should_pause_the_wave_of_a_task_whose_run_hit_the_quota(self):
        # Arrange
        rate_limited = {
            **create_run_result(FIRST_RUN, "failed", "2026-10-19T08:50:00Z"),
            "wave": WAVE,
            "task": "T7",
            "error_class": "rate_limit",
        }
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), rate_limited])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T08:50:00Z",
                    "event": "run.finished",
                    "run": ANY,
                    "segment": 1,
                    "procedure": "deliver",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b74",
                    "main_turns": 12,
                    "total_turns": 12,
                    "duration_ms": 4200,
                    "usage": None,
                    "outcome": "failed",
                    "error_class": "rate_limit",
                    "exit": 0,
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "nulls": {},
                    "message": "the task is delivered",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.blocked",
                    "wave": "tidepool_w16",
                    "reason": "quota",
                    "resume_at": "2026-10-19T09:30:00Z",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "blocked:quota",
                },
            ],
        )

    def test_should_pause_the_wave_until_the_hour_the_quota_resets(self):
        # Arrange
        rate_limited = {
            **create_run_result(FIRST_RUN, "failed", "2026-10-19T08:50:00Z"),
            "wave": WAVE,
            "task": "T7",
            "error_class": "rate_limit",
            "reset": {"hour": "15:00", "timezone": "UTC"},
        }
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), rate_limited])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T08:50:00Z",
                    "event": "run.finished",
                    "run": ANY,
                    "segment": 1,
                    "procedure": "deliver",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b74",
                    "main_turns": 12,
                    "total_turns": 12,
                    "duration_ms": 4200,
                    "usage": None,
                    "outcome": "failed",
                    "error_class": "rate_limit",
                    "exit": 0,
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "nulls": {},
                    "message": "the task is delivered",
                    "reset": {
                        "hour": "15:00",
                        "timezone": "UTC",
                    },
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.blocked",
                    "wave": "tidepool_w16",
                    "reason": "quota",
                    "resume_at": "2026-10-19T15:00:00Z",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "blocked:quota",
                },
            ],
        )

    def test_should_move_the_task_whose_run_hit_the_quota_to_paused_on_the_quota(self):
        # Arrange
        rate_limited = {
            **create_run_result(FIRST_RUN, "failed", "2026-10-19T08:50:00Z"),
            "wave": WAVE,
            "task": "T7",
            "error_class": "rate_limit",
        }
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), rate_limited])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T08:50:00Z",
                    "event": "run.finished",
                    "run": ANY,
                    "segment": 1,
                    "procedure": "deliver",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b74",
                    "main_turns": 12,
                    "total_turns": 12,
                    "duration_ms": 4200,
                    "usage": None,
                    "outcome": "failed",
                    "error_class": "rate_limit",
                    "exit": 0,
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "nulls": {},
                    "message": "the task is delivered",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.blocked",
                    "wave": "tidepool_w16",
                    "reason": "quota",
                    "resume_at": "2026-10-19T09:30:00Z",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "blocked:quota",
                },
            ],
        )

    def test_should_record_the_wave_resumed_once_its_pause_on_the_quota_is_over(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        stopped_run = {
            **create_run_record(FIRST_RUN, WAVE, "T7"),
            "procedure_path": "build-task",
            "project": "tidepool",
            "cwd": str(self.worktree),
        }
        write_run(self.root / "state", stopped_run, create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"))
        finished = {**create_run_result(FIRST_RUN, "failed", "2026-10-18T10:00:00Z"), "wave": WAVE, "task": "T7"}
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("running"),
                create_unread_profile(FIRST_RUN, "2026-10-18T10:00:00Z", finished_at="2026-10-18T10:00:00Z"),
                finished,
                PAUSED_ON_THE_QUOTA_UNTIL_08,
                _record_task_state("blocked:quota"),
            ],
        )
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "run.profiled",
                    "run": ANY,
                    "segment": 1,
                    "finished_at": "2026-10-18T10:00:00Z",
                    "reading": "nothing",
                    "families": {},
                    "checks": [],
                },
                {
                    "schema_version": 3,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "run.finished",
                    "run": ANY,
                    "segment": 1,
                    "procedure": "deliver",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b74",
                    "main_turns": 12,
                    "total_turns": 12,
                    "duration_ms": 4200,
                    "usage": None,
                    "outcome": "failed",
                    "error_class": None,
                    "exit": 0,
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "nulls": {},
                    "message": "the task is delivered",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T07:30:00Z",
                    "event": "wave.blocked",
                    "wave": "tidepool_w16",
                    "reason": "quota",
                    "resume_at": "2026-10-19T08:00:00Z",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "blocked:quota",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.resumed",
                    "wave": "tidepool_w16",
                    "reason": "quota",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                    "reason": "resumed after the quota reset",
                },
            ],
        )

    def test_should_pause_the_wave_on_an_unavailable_forge_account_and_launch_none_of_its_tasks(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [WAVE_STARTED, FORGE_ACCOUNT_UNAVAILABLE])
        configuration = self.root / "config" / "config.toml"
        configuration.write_text(
            configuration.read_text(encoding="utf-8") + '[forge_accounts]\nbuild = "octo-bot"\n', encoding="utf-8"
        )
        runtime = self._create_runtime(TASK_TO_DELIVER, create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI))
        no_launch = []

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T08:00:00Z",
                    "event": "forge_account.unavailable",
                    "login": "octo-bot",
                    "key": "build",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.parked",
                    "wave": "tidepool_w16",
                    "reason": "forge_account",
                },
            ],
        )
        self.assertEqual(self.spawn.argvs, no_launch)

    def test_should_launch_the_tasks_of_a_wave_resumed_after_its_pause_on_the_forge_account(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                WAVE_STARTED,
                FORGE_ACCOUNT_UNAVAILABLE,
                PAUSED_ON_THE_FORGE_ACCOUNT,
                RESUMED_FROM_THE_FORGE_ACCOUNT,
            ],
        )
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    f"{self.root}/tidepool/.brigade/worktrees/T7",
                    "--project",
                    "tidepool",
                    "--brief",
                    f"{self.root}/state/briefs/tidepool_w16-T7.md",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_pause_the_wave_of_a_task_whose_run_lost_the_client_login_and_launch_none_of_its_tasks(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), RUN_FINISHED_ON_THE_CLIENT_LOGIN])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))
        no_launch = []

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
                {
                    "schema_version": 3,
                    "ts": "2026-10-19T08:50:00Z",
                    "event": "run.finished",
                    "run": FIRST_RUN,
                    "segment": 1,
                    "procedure": "deliver",
                    "slot": "build",
                    "role": "builder",
                    "client": "fake",
                    "project": None,
                    "session": "session-b74",
                    "main_turns": 12,
                    "total_turns": 12,
                    "duration_ms": 4200,
                    "usage": None,
                    "outcome": "failed",
                    "error_class": "authentication",
                    "exit": 0,
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "nulls": {},
                    "message": "Failed to authenticate: this login reached its time limit and cannot be renewed.",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.parked",
                    "wave": "tidepool_w16",
                    "reason": "client_login",
                },
            ],
        )
        self.assertEqual(self.spawn.argvs, no_launch)

    def test_should_name_on_stderr_how_to_resume_the_wave_it_pauses_on_the_client_login(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), RUN_FINISHED_ON_THE_CLIENT_LOGIN])
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            "brigade tick: the wave tidepool_w16 parked: the login of its AI client is lost;"
            " sign in to the client again, then run brigade wave resume tidepool_w16\n",
            errors.getvalue(),
        )

    def test_should_launch_again_the_task_whose_run_lost_the_client_login_once_its_wave_is_resumed(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        write_ledger(
            self.root,
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                WAVE_STARTED,
                _record_task_state("running"),
                RUN_FINISHED_ON_THE_CLIENT_LOGIN,
                PAUSED_ON_THE_CLIENT_LOGIN,
                RESUMED_FROM_THE_CLIENT_LOGIN,
            ],
        )
        runtime = self._create_runtime(TASK_TO_DELIVER, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    f"{self.root}/tidepool/.brigade/worktrees/T7",
                    "--project",
                    "tidepool",
                    "--brief",
                    f"{self.root}/state/briefs/tidepool_w16-T7.md",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_leave_open_a_pull_request_failing_its_preflight(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("pr_open"), TASK_PR_OPENED])
        failing_checks = {**PULL_REQUEST_DETAILS, "checks": [{"name": "ci", "conclusion": "failure"}]}
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(OPEN_PULL_REQUEST, failing_checks))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "pr_open",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [
                        {
                            "name": "ancestry",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "checks",
                            "result": "fail",
                            "findings": ["ci: failure"],
                        },
                        {
                            "name": "corpus",
                            "result": "ok",
                            "findings": [],
                            "commands": [
                                {"command": "awawa fmt --check .", "exit_code": 0},
                                {"command": "awawa lint --strict .", "exit_code": 0},
                            ],
                        },
                        {
                            "name": "promotion",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "untouched_files",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "privacy",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "body",
                            "result": "ok",
                            "findings": [],
                        },
                        {
                            "name": "size",
                            "result": "info",
                            "findings": ["0 files", "0 lines", "0 packages", "0 layers"],
                        },
                    ],
                },
            ],
        )

    def test_should_close_with_no_report_a_wave_whose_tasks_are_merged_or_parked(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("merged")])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )

    def test_should_leave_ratified_the_pattern_whose_request_the_closed_wave_delivers(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("merged"), WAVE_REPORTED])
        (self.root / "config" / "patterns.awawa").write_text(
            'PATTERN CartTimeouts\n\tTITLE "the cart tests fail on a timeout"\n\tSTATUS ratified\n\tACTION wave\n',
            encoding="utf-8",
        )
        request_from_the_pattern = (
            "tidepool_r1",
            (("PROJECT", "@PROJECT.tidepool"), ("MILESTONE", "M4"), ("FROM", "@PATTERN.CartTimeouts")),
        )
        runtime = self._create_runtime(
            TASK_DELIVERED, create_forge(MERGED_PULL_REQUEST, NO_DETAILS_ASKED), requests=(request_from_the_pattern,)
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            (self.root / "config" / "patterns.awawa").read_text(encoding="utf-8"),
            'PATTERN CartTimeouts\n\tTITLE "the cart tests fail on a timeout"\n\tSTATUS ratified\n\tACTION wave\n',
        )

    def test_should_close_a_reported_wave_once_its_integration_pull_request_is_merged(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("merged"), WAVE_REPORTED])
        runtime = self._create_runtime(TASK_DELIVERED, create_forge(MERGED_PULL_REQUEST, NO_DETAILS_ASKED))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T12:00:00Z",
                    "event": "wave.reported",
                    "wave": "tidepool_w16",
                    "run": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.closed",
                    "wave": "tidepool_w16",
                },
            ],
        )


WAVE_OF_TWO_TASKS_STARTED = {**WAVE_STARTED, "tasks": ["T7", "T8"]}
TASK_AFTER_T7 = (
    ("TITLE", "Tide table"),
    ("TYPE", "feat"),
    ("MILESTONE", "@MILESTONE.M4"),
    ("STATUS", "todo"),
    ("AFTER", "@TASK.T7"),
)
GREEN_PULL_REQUEST = {**OPEN_PULL_REQUEST, "checks": [{"name": "ci", "conclusion": "success"}]}
TASK_PASSED_AT_THE_HEAD = {
    "schema_version": 1,
    "ts": "2026-10-18T11:45:00Z",
    "event": "task.verdict",
    "project": "tidepool",
    "wave": "tidepool_w16",
    "task": "T7",
    "pr": 42,
    "head": "8885daa",
    "verdict": "pass",
    "findings": [],
    "login": None,
}


LEDGER_OF_A_VERIFIED_TASK = [
    CUT_OF_M4_ON_THE_WAVE_BRANCH,
    WAVE_OF_TWO_TASKS_STARTED,
    TASK_PR_OPENED,
    TASK_PREFLIGHTED_AT_THE_HEAD,
    TASK_PASSED_AT_THE_HEAD,
    _record_task_state("verified"),
]
OTHER_TASK_PASSED = {**TASK_PASSED_AT_THE_HEAD, "task": "T8", "pr": 43}
SAME_TASK_PASSED_IN_ANOTHER_WAVE = {**TASK_PASSED_AT_THE_HEAD, "wave": "tidepool_w15", "pr": 41}


class ForgeWithNothingToCollectDouble:
    def list_check_runs(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "check_runs": []}

    def list_pull_requests(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_requests": []}

    def list_review_threads(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "threads": []}


class MergingForgeDouble(ForgeWithNothingToCollectDouble):
    def __init__(self, found_by_branch: dict):
        self.found_by_branch = found_by_branch
        self.merges = []

    def find_pull_request(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_request": self.found_by_branch.get(request["branch"])}

    def merge_pull_request(self, request: dict, runtime) -> dict:
        self.merges.append(request)
        return {"schema_version": 1}

    def describe_account(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "login": "tidepool-cli"}


class MergingForgeWithAnUnreadableAccountDouble(MergingForgeDouble):
    def describe_account(self, request: dict, runtime) -> dict:
        raise BrigadeError("gh api user failed")


class MergingForgeRefusingAMovedHeadDouble(MergingForgeDouble):
    def __init__(self, found_by_branch: dict, pushed_head: str):
        super().__init__(found_by_branch)
        self.pushed_head = pushed_head

    def merge_pull_request(self, request: dict, runtime) -> dict:
        if request["head"] != self.pushed_head:
            raise BrigadeError("gh pr merge failed: Head branch was modified. Review and try the merge again.")
        return super().merge_pull_request(request, runtime)


class TickMergingAVerifiedTaskTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CONFIGURATION_OF_A_TWO_DAY_STALL, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        (self.repository / ".brigade" / "worktrees" / "T8").mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        self.forge = MergingForgeDouble({"feature/T7-tide-table": GREEN_PULL_REQUEST})
        write_ledger(self.root, LEDGER_OF_A_VERIFIED_TASK)
        self.runtime = self._create_runtime(self.forge)

    def _create_runtime(self, forge: MergingForgeDouble) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_DELIVERED, "T8": TASK_AFTER_T7},
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, MACHINE_OUTPUTS),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def _read_events(self) -> list[dict]:
        return list(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_merge_the_pull_request_by_the_method_of_the_project(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.forge.merges,
            [
                {
                    "repository": str(self.repository),
                    "number": 42,
                    "method": "rebase",
                    "head": "8885daa",
                    "environment": {},
                }
            ],
        )

    def test_should_start_its_counts_again_on_an_act_that_failed(self):
        # Arrange
        forge = MergingForgeRefusingAMovedHeadDouble(
            {"feature/T7-tide-table": GREEN_PULL_REQUEST}, pushed_head="9010166"
        )
        sleep_record_file = self.root / "state" / "sleep.json"
        write_json_atomically(sleep_record_file, SleepRecord(ticks_at_rest=11).to_document())

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(read_sleep_record(sleep_record_file).ticks_at_rest, 0)

    def test_should_record_a_merge_refused_because_the_head_moved_as_a_failed_action_and_no_merge(self):
        # Arrange
        forge = MergingForgeRefusingAMovedHeadDouble(
            {"feature/T7-tide-table": GREEN_PULL_REQUEST}, pushed_head="9010166"
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(
            self._read_events()[len(LEDGER_OF_A_VERIFIED_TASK) :],
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "tick.action_failed",
                    "action": "MergePullRequest",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "milestone": None,
                    "branch": None,
                    "order": None,
                    "study": None,
                    "worktree": None,
                    "run": None,
                    "segment": None,
                    "error": "gh pr merge failed: Head branch was modified. Review and try the merge again.",
                },
            ],
        )

    def test_should_record_in_the_inbox_the_stall_of_a_task_it_takes_no_action_on_past_the_delay(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        forge = MergingForgeRefusingAMovedHeadDouble(
            {"feature/T7-tide-table": GREEN_PULL_REQUEST}, pushed_head="9010166"
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(
            read_inbox(self.root / "state", FIXED_NOW),
            (
                Signal(
                    id="d5dbc2f5644c278e9eae3089e6a8ff52417544a77c8be929eec8c364ffc12262",
                    fingerprint="stall:tidepool:tidepool_w16:T8",
                    kind="stall",
                    project="tidepool",
                    count=1,
                    age_s=0,
                    status="new",
                    evidence={"wave": "tidepool_w16", "task": "T8", "last_action": "2026-10-18T09:00:00Z"},
                ),
            ),
        )

    def test_should_record_no_stall_of_a_task_it_launches_in_a_later_round(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        no_signal = ()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(read_inbox(self.root / "state", FIXED_NOW), no_signal)

    def test_should_count_the_stall_it_records_among_the_actions_applied(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        forge = MergingForgeRefusingAMovedHeadDouble(
            {"feature/T7-tide-table": GREEN_PULL_REQUEST}, pushed_head="9010166"
        )

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(document["actions_applied"], 3)

    def test_should_count_the_stall_it_cannot_record_among_the_actions_failed(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "state" / "inbox").write_text("", encoding="utf-8")
        forge = MergingForgeRefusingAMovedHeadDouble(
            {"feature/T7-tide-table": GREEN_PULL_REQUEST}, pushed_head="9010166"
        )

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(document["actions_failed"], 2)

    def test_should_print_the_stall_with_the_instant_of_its_last_action_on_a_dry_run(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertIn(
            {
                "action": "SignalStall",
                "project": "tidepool",
                "wave": "tidepool_w16",
                "task": "T8",
                "last_action": "2026-10-18T09:00:00Z",
            },
            json.loads(json.dumps(document["decisions"])),
        )

    def test_should_print_the_merge_with_the_head_it_names_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {
                    "action": "MergePullRequest",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "method": "rebase",
                    "head": "8885daa",
                },
                {"action": "CollectCheckRuns", "project": "tidepool"},
                {"action": "CollectReviewThreads", "project": "tidepool"},
            ],
        )

    def test_should_merge_nothing_when_the_login_the_merge_would_run_as_cannot_be_read(self):
        # Arrange
        forge = MergingForgeWithAnUnreadableAccountDouble({"feature/T7-tide-table": GREEN_PULL_REQUEST})
        runtime = self._create_runtime(forge)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(forge.merges, [])

    def test_should_record_the_merge_with_the_login_it_ran_as_and_the_task_merged(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7", "T8"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:45:00Z",
                    "event": "task.verdict",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "verdict": "pass",
                    "findings": [],
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verified",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "pr.merged",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "rounds": 1,
                    "login": "tidepool-cli",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T8",
                    "state": "running",
                },
            ],
        )

    def test_should_count_as_review_rounds_the_verdicts_of_the_merged_task_in_its_wave_alone(self):
        # Arrange
        write_ledger(self.root, [*LEDGER_OF_A_VERIFIED_TASK, OTHER_TASK_PASSED, SAME_TASK_PASSED_IN_ANOTHER_WAVE])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7", "T8"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:45:00Z",
                    "event": "task.verdict",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "verdict": "pass",
                    "findings": [],
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verified",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:45:00Z",
                    "event": "task.verdict",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T8",
                    "pr": 43,
                    "head": "8885daa",
                    "verdict": "pass",
                    "findings": [],
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:45:00Z",
                    "event": "task.verdict",
                    "project": "tidepool",
                    "wave": "tidepool_w15",
                    "task": "T7",
                    "pr": 41,
                    "head": "8885daa",
                    "verdict": "pass",
                    "findings": [],
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "pr.merged",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "rounds": 1,
                    "login": "tidepool-cli",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T8",
                    "state": "running",
                },
            ],
        )

    def test_should_start_the_dependent_of_the_merged_task_in_the_same_tick(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T8",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.root / "tidepool" / ".brigade" / "worktrees" / "T8"),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T8.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T8",
                    "--run-id",
                    ANY,
                )
            ],
        )


NO_PULL_REQUEST_FROM_ANY_BRANCH = {}
INTEGRATION_PULL_REQUEST_OPEN_INTO_MAIN = {
    "number": 206,
    "state": "open",
    "checks": [],
    "review": None,
    "behind": False,
    "head": "8885daa",
    "base": "main",
    "updated_at": "2026-10-18T11:00:00Z",
}


class OpeningForgeDouble:
    def __init__(self, found_by_branch: dict):
        self.found_by_branch = found_by_branch
        self.opened = []

    def find_pull_request(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_request": self.found_by_branch.get(request["branch"])}

    def open_pull_request(self, request: dict, runtime) -> dict:
        self.opened.append(request)
        return {"schema_version": 1, "url": "https://github.com/octo/tidepool/pull/77", "number": 77}

    def describe_account(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "login": "tidepool-cli"}

    def list_check_runs(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "check_runs": []}

    def list_pull_requests(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_requests": []}

    def list_review_threads(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "threads": []}


def _resolve_the_collectors_beside(resolve_plugin, root: Path):
    places = locate_collectors(root, create_test_paths(root))
    check_runs = resolve_collector("check-runs", places)
    pr_threads = resolve_collector("pr-threads", places)

    def resolve(kind: str, name: str, **options):
        if (kind, name) == ("collector", "check-runs"):
            return check_runs
        if (kind, name) == ("collector", "pr-threads"):
            return pr_threads
        return resolve_preflight_kinds_or(resolve_plugin)(kind, name, **options)

    return resolve


class TickCuttingTheBranchOfAMilestoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.forge = OpeningForgeDouble(NO_PULL_REQUEST_FROM_ANY_BRANCH)
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("merged"), CUT_OF_M4])
        self.runtime = self._create_runtime(self.forge)

    def _create_runtime(self, forge: OpeningForgeDouble, task: tuple = TASK_DELIVERED) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": task},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, ("git", "ls-remote"): ""}),
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def _read_events(self) -> list[dict]:
        return list(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_record_the_cut_of_the_branch_of_the_milestone_with_the_login_of_the_cli(self):
        # Arrange
        write_ledger(self.root, [])
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        answers = {
            **MACHINE_ANSWERS,
            ("git", "ls-remote"): ProcessAnswer(stdout=""),
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/tides"): ProcessAnswer(exit_code=1),
            ("git", "ls-remote", "--quiet", "--exit-code", "--heads", "origin", "refs/heads/integration/tides"): (
                ProcessAnswer(exit_code=2)
            ),
            ("git", "branch", "--quiet", "integration/tides", "origin/main"): ProcessAnswer(),
            ("git", "push", "--quiet", "origin", "integration/tides"): ProcessAnswer(),
            ("git", "push", "--quiet", "origin", "origin/main:refs/heads/integration/tides"): ProcessAnswer(),
        }
        runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=ScriptedProcessRunner(answers, fallback=create_corpus_double(corpus)).run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, self.forge), self.root
            ),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn({**CUT_OF_M4, "ts": ANY}, self._read_events())


DIGEST_OF_T7_TO_DELIVER = "ea6114be5c96ba7d91c8603bbf8a7722c0fe6cab82bc413c1fa9476a8c24c2c8"
WAVE_PR_OPENED = {
    "schema_version": 1,
    "ts": "2026-10-18T12:30:00Z",
    "event": "wave.pr_opened",
    "wave": "tidepool_w16",
    "pr": 206,
    "login": "tidepool-cli",
}


class TickStartingAndCuttingWavesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        outputs = {
            **MACHINE_ANSWERS,
            ("git", "branch", "--quiet"): ProcessAnswer(),
        }
        self.machine = ScriptedProcessRunner(outputs, fallback=create_corpus_double(corpus))
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=self.machine.run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=create_plugin_resolution(
                TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
            ),
        )

    def _miss_the_branch(self, branch: str) -> None:
        verify = ("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
        self.machine.answers[verify] = ProcessAnswer(exit_code=1)

    def test_should_start_a_wave_of_the_candidates_of_a_project_without_one(self):
        # Arrange
        self._miss_the_branch("integration/tidepool_w1")
        self._miss_the_branch("integration/tides")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[1]),
            {
                "schema_version": 2,
                "ts": ANY,
                "event": "wave.started",
                "wave": "tidepool_w1",
                "project": "tidepool",
                "tasks": ["T7"],
                "task_digests": {"T7": DIGEST_OF_T7_TO_DELIVER},
            },
        )

    def test_should_pause_before_any_run_the_wave_a_forge_login_of_which_prints_no_token(self):
        # Arrange
        self._miss_the_branch("integration/tidepool_w1")
        self._miss_the_branch("integration/tides")
        (self.root / "config" / "config.toml").write_text(
            f'{CLIENT_AND_DOCUMENT_CONFIGURATION}\n[forge_accounts]\nreview = "prudence-bot"\n', encoding="utf-8"
        )
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        answers = {
            **self.machine.answers,
            ("git", "ls-remote"): ProcessAnswer(exit_code=2),
            ("git", "push", "--quiet", "origin"): ProcessAnswer(),
        }
        machine = ScriptedProcessRunner(answers, fallback=create_corpus_double(corpus))
        forge = ForgeDouble(
            {
                "read_login_environment": lambda request: {"schema_version": 1, "environment": None},
                "describe_account": lambda request: {"schema_version": 1, "login": "octo-cli"},
                "list_pull_requests": lambda request: {"schema_version": 1, "pull_requests": []},
                "find_pull_request": lambda request: {"schema_version": 1, "pull_request": None},
                "list_check_runs": lambda request: {"schema_version": 1, "check_runs": []},
            }
        )
        spawner = SpawnRecorderDouble()
        runtime = dataclasses.replace(
            self.runtime,
            run_process=machine.run,
            spawn_process=spawner.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE, forge),
        )

        # Act
        with redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[-1]),
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "wave.parked",
                "wave": "tidepool_w1",
                "reason": "forge_account",
            },
        )
        self.assertEqual(spawner.argvs, [])

    def test_should_cut_the_branch_of_the_milestone_a_todo_task_names_before_its_wave_starts(self):
        # Arrange
        self._miss_the_branch("integration/tides")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[0]),
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "milestone.branch_cut",
                "project": "tidepool",
                "milestone": "M4",
                "branch": "integration/tides",
                "login": None,
            },
        )
        self.assertEqual(json.loads(ledger[1])["event"], "wave.started")

    def test_should_print_the_cut_of_the_milestone_branch_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [{"action": "CutMilestoneBranch", "project": "tidepool", "milestone": "M4", "branch": "integration/tides"}],
        )

    def test_should_name_no_candidate_wave_it_starts_on_a_dry_run(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4])

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(document["waves_not_started"], [])

    def test_should_name_the_candidate_wave_it_starts_not_while_its_milestone_branch_is_cut_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["waves_not_started"],
            [{"project": "tidepool", "milestone": "M4", "cause": "the branch of M4 is cut in this round"}],
        )

    def test_should_name_on_stderr_the_milestone_whose_unrecorded_branch_it_refuses_to_cut(self):
        # Arrange
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            "brigade tick: CutMilestoneBranch failed: @MILESTONE.M4: the branch integration/tides exists and no"
            " milestone.branch_cut records it\n",
            errors.getvalue(),
        )


WAVE_STARTED_ON_T7_AS_ITS_RUN_READ = {**WAVE_STARTED, "task_digests": {"T7": DIGEST_OF_T7_TO_DELIVER}}
BUILD_RUN_OF_T7_BLOCKED_ON_A_QUESTION = {
    **create_run_result(FIRST_RUN, "blocked", "2026-10-18T10:00:00Z"),
    "wave": "tidepool_w16",
    "task": "T7",
    "message": "Which forge does the check run against?\nbrigade-end: blocked",
}


class TickServingATaskWhoseRunEndedBlockedOnAQuestionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        machine = ScriptedProcessRunner(MACHINE_ANSWERS, fallback=create_corpus_double(corpus))
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=machine.run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=create_plugin_resolution(
                TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
            ),
        )
        blocked_run = {**create_run_record(FIRST_RUN, "tidepool_w16", "T7"), "project": "tidepool"}
        write_run(self.root / "state", blocked_run, BUILD_RUN_OF_T7_BLOCKED_ON_A_QUESTION)
        write_ledger(
            self.root,
            [
                CUT_OF_M4,
                WAVE_STARTED_ON_T7_AS_ITS_RUN_READ,
                _record_task_state("running"),
                BUILD_RUN_OF_T7_BLOCKED_ON_A_QUESTION,
            ],
        )

    def _read_ledger_text(self) -> str:
        return (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8")

    def test_should_start_no_second_wave_for_the_same_blocked_task_over_two_ticks(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(self._read_ledger_text().count('"event": "wave.started"'), 1)

    def test_should_park_the_task_on_the_question_and_close_its_wave(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn("blocked: Which forge does the check run against?", self._read_ledger_text())
        self.assertIn('"event": "wave.closed"', self._read_ledger_text())


MILESTONE_BRANCH_DESCENT = ("git", "merge-base", "--is-ancestor", "main", "integration/tides")
FORGE_MILESTONE_BRANCH_DESCENT = ("git", "merge-base", "--is-ancestor", "origin/main", "origin/integration/tides")
REBASE_OF_THE_MILESTONE_BRANCH = ("git", "rebase", "--fork-point", "main")
FORGE_REBASE_OF_THE_MILESTONE_BRANCH = ("git", "rebase", "--fork-point", "origin/main")
REBASE_OF_THE_WAVE_BRANCH = ("git", "rebase", "--fork-point", "integration/tides")
OUTPUTS_OF_A_MILESTONE_BRANCH_MAIN_HAS_OUTRUN = {
    **MACHINE_ANSWERS,
    ("git", "branch", "--quiet"): ProcessAnswer(),
    ("git", "reset"): ProcessAnswer(),
    ("git", "rev-parse", "HEAD"): ProcessAnswer(stdout=f"{WAVE_HEAD}\n"),
    REBASE_OF_THE_MILESTONE_BRANCH: ProcessAnswer(),
    ("git", "rev-parse", "--quiet", "--verify", "REBASE_HEAD"): ProcessAnswer(stdout="f02da32\n"),
    ("git", "rebase", "--abort"): ProcessAnswer(),
    ("awawa", "fmt", "--check", "."): ProcessAnswer(),
    ("awawa", "lint", "--strict", "."): ProcessAnswer(),
}
NO_ACTIVE_MILESTONE = ProcessAnswer(stdout='{"entities": []}')
BLOCKED_REBASE_OF_THE_MILESTONE_BRANCH = {
    **create_run_result(FIRST_RUN, "blocked", "2026-10-18T10:00:00Z"),
    "message": "Keep the guard of plan.py or drop it?\nbrigade-end: blocked",
}
LAUNCH_OF_THE_BLOCKED_REBASE_RUN_ON_THE_HEADS_THAT_STAND = {
    "schema_version": 1,
    "ts": "2026-10-18T09:45:00Z",
    "event": "milestone.rebase_launched",
    "project": "tidepool",
    "milestone": "M4",
    "branch": "integration/tides",
    "run": FIRST_RUN,
    "main_head": "8885daa",
    "branch_head": "8885daa",
}
LAUNCH_OF_THE_BLOCKED_REBASE_RUN_BEFORE_MAIN_MOVED = {
    **LAUNCH_OF_THE_BLOCKED_REBASE_RUN_ON_THE_HEADS_THAT_STAND,
    "main_head": "4c1d2e0",
}
NO_LAUNCH_RECORDED = ()


class MilestoneBranchRebasingRunnerDouble(ScriptedProcessRunner):
    def __init__(self, answers: dict, fallback, rebase: tuple, descent: tuple):
        super().__init__({**answers, descent: ProcessAnswer(exit_code=1)}, fallback)
        self.head_after_rebase = WAVE_HEAD
        self.rebase = rebase
        self.descent = descent

    def run(self, request):
        record = super().run(request)
        if request.argv == self.rebase and record.exit_code == 0:
            self.answers[self.descent] = ProcessAnswer()
            self.answers[("git", "rev-parse", "HEAD")] = ProcessAnswer(stdout=f"{self.head_after_rebase}\n")
        return record


class TickRebasingAMilestoneBranchMainHasOutrunTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.worktree = self.root / "tidepool" / ".brigade" / "worktrees" / "integration-tides"
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [CUT_OF_M4])
        self.spawn = SpawnRecorderDouble()
        self._create_runtime()

    def _create_runtime(
        self,
        forge: tuple = (),
        answers: dict | None = None,
        red_branch: str | None = None,
        pull_requests: dict = NO_PULL_REQUEST_FROM_ANY_BRANCH,
    ):
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"), *forge)},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        self.machine = MilestoneBranchRebasingRunnerDouble(
            {
                **OUTPUTS_OF_A_MILESTONE_BRANCH_MAIN_HAS_OUTRUN,
                ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/tidepool_w1"): ProcessAnswer(
                    exit_code=1
                ),
                **(answers or {}),
            },
            fallback=create_corpus_double(corpus),
            rebase=FORGE_REBASE_OF_THE_MILESTONE_BRANCH if forge else REBASE_OF_THE_MILESTONE_BRANCH,
            descent=FORGE_MILESTONE_BRANCH_DESCENT if forge else MILESTONE_BRANCH_DESCENT,
        )
        forge_double = OpeningForgeDouble(pull_requests) if forge else create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
        forge_name = dict(forge).get("FORGE", "github")
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_the_worktree_at_its_addition(self.machine.run),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_serve_the_forge_double_as(
                forge_name,
                _resolve_the_collectors_beside(
                    create_plugin_resolution(TURN_COUNTING_PROBE, RedBranchForgeDouble(forge_double, red_branch)),
                    self.root,
                ),
            ),
        )

    def _open_the_pull_request_of_the_milestone(self) -> None:
        self._create_runtime(
            forge=(("FORGE", "github"),),
            answers={
                FORGE_REBASE_OF_THE_MILESTONE_BRANCH: ProcessAnswer(),
                ("git", "push", "--quiet", f"--force-with-lease=integration/tides:{WAVE_HEAD}"): ProcessAnswer(),
                ("git", "ls-remote"): ProcessAnswer(exit_code=2),
                ("git", "push", "--quiet", "origin"): ProcessAnswer(),
            },
            pull_requests={MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_OPEN},
        )

    def _stop_the_rebase_on_a_conflict(self) -> None:
        self.machine.answers[REBASE_OF_THE_MILESTONE_BRANCH] = ProcessAnswer(
            exit_code=1, stderr="CONFLICT (content): Merge conflict in src/tides.py"
        )

    def _block_the_last_rebase_run(
        self,
        launches: tuple[dict, ...] = (LAUNCH_OF_THE_BLOCKED_REBASE_RUN_ON_THE_HEADS_THAT_STAND,),
        opened: tuple[dict, ...] = (),
    ) -> None:
        blocked_run = {
            **create_run_record(FIRST_RUN, None, None),
            "slot": "rebase",
            "project": "tidepool",
            "worktree": str(self.worktree),
        }
        write_run(self.root / "state", blocked_run, BLOCKED_REBASE_OF_THE_MILESTONE_BRANCH)
        write_ledger(self.root, [CUT_OF_M4, *opened, *launches, BLOCKED_REBASE_OF_THE_MILESTONE_BRANCH])

    def test_should_name_on_stderr_the_red_main_branch_holding_the_rebase_of_the_milestone_branch(self):
        # Arrange
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            f"brigade tick: the rebase of integration/tides waits: main is red at {WAVE_HEAD}, `make test` failed\n",
            errors.getvalue(),
        )
        self.assertNotIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_keep_the_rebase_of_the_milestone_branch_among_the_acts_held(self):
        # Arrange
        write_commit_checks(self.root, WAVE_HEAD, FAILED)

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            read_sleep_record(self.root / "state" / "sleep.json").holds,
            ("main is red at 8885daa, `make test` failed, which holds integration/tides of tidepool",),
        )

    def test_should_hold_the_rebase_of_the_milestone_branch_on_the_check_runs_the_forge_of_the_project_lists(self):
        # Arrange
        self._create_runtime(
            forge=(("FORGE", FORGE_OF_NO_GITHUB),),
            answers={("git", "ls-remote"): ProcessAnswer(exit_code=2)},
            red_branch="main",
        )
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            f"brigade tick: the rebase of integration/tides waits: main is red at {WAVE_HEAD}, `ci / tests` failed\n",
            errors.getvalue(),
        )

    def test_should_launch_one_run_repairing_the_red_main_branch_on_a_fix_branch_cut_from_its_head(self):
        # Arrange
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        repair = self.root / "tidepool" / ".brigade" / "worktrees" / f"fix-repair-main-{WAVE_HEAD}"

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, ("git", "worktree", "add", "--quiet", "-b")),
            [("git", "worktree", "add", "--quiet", "-b", f"fix/repair-main-{WAVE_HEAD}", str(repair), WAVE_HEAD)],
        )
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    f"branch=fix/repair-main-{WAVE_HEAD}",
                    f"head={WAVE_HEAD}",
                    "into=main",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(repair),
                    "--project",
                    "tidepool",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_rebase_the_milestone_branch_onto_main_before_the_wave_of_its_candidates_starts_on_it(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[1]),
            {
                "schema_version": 2,
                "ts": ANY,
                "event": "wave.started",
                "wave": "tidepool_w1",
                "project": "tidepool",
                "tasks": ["T7"],
                "task_digests": {"T7": DIGEST_OF_T7_TO_DELIVER},
            },
        )
        self.assertIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_record_the_rebase_of_the_milestone_branch_with_its_heads_before_and_after(self):
        # Arrange
        self.machine.head_after_rebase = "9b41d08"

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[1]),
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "milestone.rebased",
                "project": "tidepool",
                "milestone": "M4",
                "branch": "integration/tides",
                "before": "8885daa",
                "after": "9b41d08",
                "waves": [],
                "login": None,
            },
        )

    def test_should_record_the_rebase_of_the_milestone_branch_of_a_forge_with_the_login_of_the_cli(self):
        # Arrange
        self._create_runtime(
            forge=(("FORGE", "github"),),
            answers={
                FORGE_REBASE_OF_THE_MILESTONE_BRANCH: ProcessAnswer(),
                ("git", "push", "--quiet", f"--force-with-lease=integration/tides:{WAVE_HEAD}"): ProcessAnswer(),
                ("git", "ls-remote"): ProcessAnswer(exit_code=2),
                ("git", "push", "--quiet", "origin"): ProcessAnswer(),
            },
        )
        self.machine.head_after_rebase = "9b41d08"

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[1]),
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "milestone.rebased",
                "project": "tidepool",
                "milestone": "M4",
                "branch": "integration/tides",
                "before": "8885daa",
                "after": "9b41d08",
                "waves": [],
                "login": "tidepool-cli",
            },
        )

    def test_should_record_no_rebase_of_the_milestone_branch_whose_head_the_rebase_left_where_it_was(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8")
        self.assertNotIn('"event": "milestone.rebased"', ledger)

    def test_should_rebase_no_milestone_branch_whose_milestone_is_no_longer_active(self):
        # Arrange
        self.machine.answers[("awawa", "status", "MILESTONE")] = NO_ACTIVE_MILESTONE

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertNotIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_rebase_onto_main_the_milestone_branch_whose_pull_request_is_open(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, *OPENING_OF_THE_PULL_REQUEST_OF_M4])
        self._open_the_pull_request_of_the_milestone()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(FORGE_REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_rebase_no_milestone_branch_whose_pull_request_is_open_and_its_rebase_run_ended_blocked(self):
        # Arrange
        self._block_the_last_rebase_run(opened=OPENING_OF_THE_PULL_REQUEST_OF_M4)
        self._open_the_pull_request_of_the_milestone()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertNotIn(FORGE_REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_decide_no_rebase_of_the_milestone_branch_whose_pull_request_is_open_while_its_rebase_run_lives(
        self,
    ):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, *OPENING_OF_THE_PULL_REQUEST_OF_M4])
        self._open_the_pull_request_of_the_milestone()
        live_run = {
            **create_run_record(FIRST_RUN, None, None),
            "slot": "rebase",
            "project": "tidepool",
            "worktree": str(self.worktree),
        }
        record_run_pid(write_run(self.root / "state", live_run, None), os.getpid())

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertNotIn(
            {"action": "CutMilestoneBranch", "project": "tidepool", "milestone": "M4", "branch": "integration/tides"},
            document["decisions"],
        )

    def test_should_launch_a_rebase_run_on_the_worktree_of_the_milestone_branch_stopped_on_a_conflict(self):
        # Arrange
        self._stop_the_rebase_on_a_conflict()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs[0],
            (
                "run",
                "start",
                "rebase-on-base",
                "base=main",
                "--slot",
                "rebase",
                "--cwd",
                str(self.worktree),
                "--project",
                "tidepool",
                "--run-id",
                ANY,
            ),
        )

    def test_should_launch_no_second_rebase_run_while_the_first_lives(self):
        # Arrange
        self._stop_the_rebase_on_a_conflict()
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(self.machine.argvs.count(REBASE_OF_THE_MILESTONE_BRANCH), 1)

    def test_should_rebase_no_open_wave_branch_whose_worktree_a_live_run_holds(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, WAVE_STARTED])
        self.machine.answers[("git", "merge-base", "--is-ancestor", "integration/tides", "HEAD")] = ProcessAnswer(
            exit_code=1
        )
        self.machine.answers[REBASE_OF_THE_WAVE_BRANCH] = ProcessAnswer()
        live_run = {
            **create_run_record(FIRST_RUN, "tidepool_w16", "T7"),
            "cwd": str(self.root / "tidepool" / ".brigade" / "worktrees" / "integration-M4"),
        }
        record_run_pid(write_run(self.root / "state", live_run, None), os.getpid())

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)
        self.assertNotIn(REBASE_OF_THE_WAVE_BRANCH, self.machine.argvs)

    def test_should_record_the_launch_of_the_rebase_run_of_the_milestone_branch_with_the_heads_it_starts_from(self):
        # Arrange
        self._stop_the_rebase_on_a_conflict()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        ledger = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            json.loads(ledger[1]),
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "milestone.rebase_launched",
                "project": "tidepool",
                "milestone": "M4",
                "branch": "integration/tides",
                "run": self.spawn.argvs[0][-1],
                "main_head": "8885daa",
                "branch_head": "8885daa",
            },
        )

    def test_should_rebase_no_milestone_branch_whose_rebase_run_ended_blocked_on_the_heads_that_stand(self):
        # Arrange
        self._block_the_last_rebase_run()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertNotIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_rebase_again_the_milestone_branch_whose_rebase_run_ended_blocked_once_main_moved(self):
        # Arrange
        self._block_the_last_rebase_run((LAUNCH_OF_THE_BLOCKED_REBASE_RUN_BEFORE_MAIN_MOVED,))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_rebase_again_the_milestone_branch_whose_blocked_rebase_run_recorded_no_heads(self):
        # Arrange
        self._block_the_last_rebase_run(NO_LAUNCH_RECORDED)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(REBASE_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_name_on_stderr_the_milestone_branch_whose_rebase_run_ended_blocked_with_its_question(self):
        # Arrange
        self._block_the_last_rebase_run()
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            "brigade tick: the rebase of integration/tides is blocked: Keep the guard of plan.py or drop it?\n",
            errors.getvalue(),
        )

    def test_should_name_no_milestone_branch_main_no_longer_outruns_though_its_rebase_run_ended_blocked(self):
        # Arrange
        self._block_the_last_rebase_run()
        self.machine.answers[MILESTONE_BRANCH_DESCENT] = ProcessAnswer()
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertNotIn("brigade tick: the rebase of integration/tides is blocked", errors.getvalue())


OUTPUTS_OF_A_LAUNCH_STOPPED_ON_A_CONFLICT = {
    **MACHINE_ANSWERS,
    ("git", "merge-base", "--is-ancestor", "integration/M4", "feature/T7-tide-table"): ProcessAnswer(exit_code=1),
    ("git", "merge-base", "--is-ancestor", "feature/T7-tide-table", "integration/M4"): ProcessAnswer(exit_code=1),
    ("git", "rebase", "--fork-point", "integration/M4"): ProcessAnswer(
        exit_code=1, stderr="CONFLICT (content): Merge conflict in src/tides.py"
    ),
    ("git", "rev-parse", "--quiet", "--verify", "REBASE_HEAD"): ProcessAnswer(stdout="f02da32\n"),
    ("git", "rebase", "--abort"): ProcessAnswer(),
    ("git", "rev-parse", "HEAD"): ProcessAnswer(stdout="4c0e214\n"),
    ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "feature/T7-tide-table^{commit}"): ProcessAnswer(
        stdout="4c0e214\n"
    ),
}
T7_HEAD = "4c0e214"
GREEN_PULL_REQUEST_AT_THE_T7_HEAD = {**GREEN_PULL_REQUEST, "head": "4c0e214"}
PASSED = 0
FAILED = 1


def write_commit_checks(root: Path, commit: str, exit_code: int) -> None:
    record = root / "state" / "commit-checks" / "tidepool" / f"{commit}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "project": "tidepool",
                "commit": commit,
                "checks": [{"command": "make test", "exit_code": exit_code}],
            }
        ),
        encoding="utf-8",
    )


OUTPUTS_OF_A_LAUNCH_FROM_THE_FORGE_STOPPED_ON_A_CONFLICT = {
    **OUTPUTS_OF_A_LAUNCH_STOPPED_ON_A_CONFLICT,
    ("git", "merge-base", "--is-ancestor", "origin/integration/M4", "feature/T7-tide-table"): ProcessAnswer(
        exit_code=1
    ),
    ("git", "rebase", "--fork-point", "origin/integration/M4"): ProcessAnswer(
        exit_code=1, stderr="CONFLICT (content): Merge conflict in src/tides.py"
    ),
}

REBASE_RUN_OF_T7 = "20261018T100000Z-5e6f70"
T7_RUNNING = {
    "schema_version": 1,
    "ts": "2026-10-18T10:00:00Z",
    "event": "task.state",
    "wave": "tidepool_w16",
    "task": "T7",
    "state": "running",
}
REBASE_OF_T7_DONE = {
    **create_run_result(REBASE_RUN_OF_T7, "done", "2026-10-18T10:30:00Z"),
    "slot": "rebase",
    "wave": "tidepool_w16",
    "task": "T7",
}


class TickLaunchingATaskWhoseChecksPassedAndWhoseBranchConflictsWithTheWaveBranchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.worktree.mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        profiled = create_unread_profile(REBASE_RUN_OF_T7, "2026-10-18T10:30:00Z", finished_at="2026-10-18T10:30:00Z")
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED, T7_RUNNING, profiled, REBASE_OF_T7_DONE])
        write_run(
            self.root / "state",
            {
                **create_run_record(REBASE_RUN_OF_T7, "tidepool_w16", "T7"),
                "slot": "rebase",
                "project": "tidepool",
                "cwd": str(self.worktree),
                "worktree": str(self.worktree),
            },
            REBASE_OF_T7_DONE,
        )
        write_commit_checks(self.root, WAVE_HEAD, PASSED)
        self.runtime = self._create_runtime()

    def _create_runtime(self, forge_name: str = "github", red_branch: str | None = None) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", forge_name))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        forge = RedBranchForgeDouble(RebasingForgeDouble([GREEN_PULL_REQUEST_AT_THE_T7_HEAD]), red_branch)
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=ScriptedProcessRunner(
                OUTPUTS_OF_A_LAUNCH_FROM_THE_FORGE_STOPPED_ON_A_CONFLICT, fallback=create_corpus_double(corpus)
            ).run,
            spawn_process=self.spawn.spawn,
            resolve_plugin=_serve_the_forge_double_as(
                forge_name,
                _resolve_the_collectors_beside(create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root),
            ),
        )

    def test_should_hold_the_launch_on_the_check_runs_the_forge_of_the_project_lists(self):
        # Arrange
        (self.root / "state" / "commit-checks" / "tidepool" / f"{WAVE_HEAD}.json").unlink()
        runtime = self._create_runtime(forge_name=FORGE_OF_NO_GITHUB, red_branch="integration/M4")
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            f"brigade tick: @TASK.T7 waits: integration/M4 is red at {WAVE_HEAD}, `ci / tests` failed\n",
            errors.getvalue(),
        )

    def test_should_launch_the_rebase_slot_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        serve_from_the_fallback(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED, T7_RUNNING, REBASE_OF_T7_DONE])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_launch_the_rebase_slot_on_the_worktree_of_the_task_instead_of_its_build(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_record_the_task_running(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        last_event = json.loads(
            (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()[-1]
        )
        self.assertEqual(
            last_event,
            {
                "schema_version": 1,
                "ts": ANY,
                "event": "task.state",
                "wave": "tidepool_w16",
                "task": "T7",
                "state": "running",
            },
        )


class TickLaunchingATaskWithoutAPullRequestWhoseBranchConflictsWithTheWaveBranchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.worktree.mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        write_commit_checks(self.root, T7_HEAD, PASSED)
        write_commit_checks(self.root, WAVE_HEAD, PASSED)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        self.machine = ScriptedProcessRunner(
            OUTPUTS_OF_A_LAUNCH_STOPPED_ON_A_CONFLICT, fallback=create_corpus_double(corpus)
        )
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=self.machine.run,
            spawn_process=self.spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE, RebasingForgeDouble([None])),
        )

    def test_should_rebase_the_branch_onto_the_wave_branch(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, GIT_REBASE),
            [("git", "rebase", "--fork-point", "integration/M4"), ("git", "rebase", "--abort")],
        )

    def test_should_launch_the_rebase_slot_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        serve_from_the_fallback(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_launch_the_rebase_slot_with_the_task_and_its_base_and_no_pull_request(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )


def create_the_worktree_at_its_addition(run_process):
    def run(request):
        if request.argv[:3] == ("git", "worktree", "add"):
            Path(request.argv[-2]).mkdir(parents=True, exist_ok=True)
        return run_process(request)

    return run


class TickHoldingTheLaunchOfAGreenTaskOffARedWaveBranchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        (self.repository / ".brigade" / "worktrees" / "T7").mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        write_commit_checks(self.root, T7_HEAD, PASSED)
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        self.machine = ScriptedProcessRunner(
            OUTPUTS_OF_A_LAUNCH_STOPPED_ON_A_CONFLICT, fallback=create_corpus_double(corpus)
        )
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_the_worktree_at_its_addition(self.machine.run),
            spawn_process=self.spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE, RebasingForgeDouble([None])),
        )

    def test_should_launch_one_run_repairing_the_red_wave_branch_in_its_worktree_and_no_build(self):
        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "branch=integration/M4",
                    f"head={WAVE_HEAD}",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.repository / ".brigade" / "worktrees" / "integration-M4"),
                    "--project",
                    "tidepool",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_no_second_repair_while_the_first_lives(self):
        # Arrange
        live_repair = {
            **create_run_record(FIRST_RUN, None, None),
            "slot": "rebase",
            "arguments": {"branch": "integration/M4", "head": WAVE_HEAD},
            "project": "tidepool",
            "cwd": str(self.repository / ".brigade" / "worktrees" / "integration-M4"),
            "worktree": str(self.repository / ".brigade" / "worktrees" / "integration-M4"),
        }
        record_run_pid(write_run(self.root / "state", live_repair, None), os.getpid())

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(self.spawn.argvs, [])

    def test_should_name_the_question_of_the_repair_ended_blocked_at_each_tick_and_launch_no_other(self):
        # Arrange
        blocked_repair = {
            **create_run_record(FIRST_RUN, None, None),
            "slot": "rebase",
            "arguments": {"branch": "integration/M4", "head": WAVE_HEAD},
            "project": "tidepool",
            "cwd": str(self.repository / ".brigade" / "worktrees" / "integration-M4"),
            "worktree": str(self.repository / ".brigade" / "worktrees" / "integration-M4"),
        }
        blocked = {
            **create_run_result(FIRST_RUN, "blocked", "2026-10-18T10:30:00Z"),
            "message": "Drop the flaky tide test or fix its clock?\nbrigade-end: blocked",
        }
        write_run(self.root / "state", blocked_repair, blocked)
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(self.spawn.argvs, [])
        self.assertEqual(
            errors.getvalue().splitlines()[-1],
            "brigade tick: the repair of integration/M4 is blocked: Drop the flaky tide test or fix its clock?",
        )

    def test_should_name_the_red_wave_branch_its_commit_and_the_command_that_failed_on_stderr(self):
        # Arrange
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            "brigade tick: @TASK.T7 waits: integration/M4 is red at 8885daa, `make test` failed\n", errors.getvalue()
        )

    def test_should_keep_the_launch_among_the_acts_held(self):
        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            read_sleep_record(self.root / "state" / "sleep.json").holds,
            ("integration/M4 is red at 8885daa, `make test` failed, which holds @TASK.T7 of tidepool",),
        )

    def test_should_record_no_state_for_the_task(self):
        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        events = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(events[-1])["event"], "wave.started")

    def test_should_launch_the_held_task_at_the_tick_that_reads_its_base_green(self):
        # Arrange
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)
        write_commit_checks(self.root, WAVE_HEAD, PASSED)

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs[-1],
            (
                "run",
                "start",
                "rebase-on-base",
                "task=@TASK.T7",
                "base=integration/M4",
                "--slot",
                "rebase",
                "--cwd",
                str(self.repository / ".brigade" / "worktrees" / "T7"),
                "--project",
                "tidepool",
                "--wave",
                "tidepool_w16",
                "--task",
                "T7",
                "--run-id",
                ANY,
            ),
        )

    def test_should_check_an_unproven_base_once_and_hold_the_launch_on_its_record_at_the_next_tick(self):
        # Arrange
        (self.root / "state" / "commit-checks" / "tidepool" / f"{WAVE_HEAD}.json").unlink()
        checkout = str(self.root / "state" / "head-checks" / "tidepool" / WAVE_HEAD)
        self.machine.answers[("awawa", "lint", "--strict", ".")] = ProcessAnswer(exit_code=1)
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.machine.argvs.count(
                (
                    "git",
                    "worktree",
                    "add",
                    "--quiet",
                    "--detach",
                    "--lock",
                    "--reason",
                    "brigade proving a head",
                    checkout,
                    WAVE_HEAD,
                )
            ),
            1,
        )

    def test_should_name_the_red_wave_branch_holding_the_launch_in_the_decisions_of_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertIn(
            {
                "action": "LaunchTask",
                "project": "tidepool",
                "wave": "tidepool_w16",
                "branch": "integration/M4",
                "task": "T7",
                "task_branch": "feature/T7-tide-table",
                "pull_request_checks": None,
                "on_fallback": False,
                "waits": "integration/M4 is red at 8885daa, `make test` failed",
            },
            document["decisions"],
        )

    def test_should_run_no_command_of_the_project_on_a_dry_run(self):
        # Arrange
        (self.root / "state" / "commit-checks" / "tidepool" / f"{WAVE_HEAD}.json").unlink()

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertIn(
            {
                "action": "LaunchTask",
                "project": "tidepool",
                "wave": "tidepool_w16",
                "branch": "integration/M4",
                "task": "T7",
                "task_branch": "feature/T7-tide-table",
                "pull_request_checks": None,
                "on_fallback": False,
            },
            document["decisions"],
        )


IS_T7_ON_THE_WAVE_BRANCH = ("git", "merge-base", "--is-ancestor", "integration/M4", "feature/T7-tide-table")
BRANCH_OFF_THE_WAVE_BRANCH = ProcessAnswer(exit_code=1)
BRANCH_DESCENDING_FROM_THE_WAVE_BRANCH = ProcessAnswer()
SHOW_T7 = ("awawa", "show", "@TASK.T7", "--json")
T7_RULED_ON_THE_WAVE_BRANCH = ProcessAnswer(
    stdout=r'{"fields": [{"name": "TITLE", "atoms": ["\"Tide table\""]}, {"name": "TYPE", "atoms": ["feat"]},'
    r' {"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}, {"name": "STATUS", "atoms": ["todo"]},'
    r' {"name": "SPEC", "atoms": ["\"the tides follow the moon\""]}]}'
)
T7_AS_IN_THE_WORKTREE = ProcessAnswer(
    stdout=r'{"fields": [{"name": "TITLE", "atoms": ["\"Tide table\""]}, {"name": "TYPE", "atoms": ["feat"]},'
    r' {"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}, {"name": "STATUS", "atoms": ["todo"]}]}'
)


class TickBriefingATaskOnTheTaskAsItReadsOnTheWaveBranchTest(unittest.TestCase):
    def _create_runtime(self, root: Path, descent: ProcessAnswer, on_the_wave_branch: ProcessAnswer) -> Runtime:
        write_operational_corpus(root)
        (root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        repository = root / "tidepool"
        (repository / ".brigade" / "worktrees" / "T7").mkdir(parents=True)
        write_ledger(root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        write_commit_checks(root, T7_HEAD, FAILED)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(repository)), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        answers = {
            **MACHINE_ANSWERS,
            ("git", "rev-parse", "HEAD"): ProcessAnswer(stdout=f"{T7_HEAD}\n"),
            IS_T7_ON_THE_WAVE_BRANCH: descent,
            ("git", "merge-base", "--is-ancestor", "feature/T7-tide-table", "integration/M4"): ProcessAnswer(
                exit_code=1
            ),
            (*SHOW_T7, str(root / "cache" / "refs" / "tidepool" / WAVE_HEAD)): on_the_wave_branch,
        }
        return create_test_runtime(
            create_test_paths(root),
            run_process=ScriptedProcessRunner(answers, fallback=create_corpus_double(corpus)).run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE, RebasingForgeDouble([None])),
        )

    def test_should_give_the_build_of_a_red_branch_off_the_wave_branch_the_task_as_it_reads_on_the_wave_branch(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        runtime = self._create_runtime(root, BRANCH_OFF_THE_WAVE_BRANCH, T7_RULED_ON_THE_WAVE_BRANCH)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            (root / "state" / "briefs" / "tidepool_w16-T7.md").read_text(encoding="utf-8"),
            "Deliver @TASK.T7 of @PROJECT.tidepool, in the wave tidepool_w16.\n"
            "\n"
            "- Base branch: integration/M4.\n"
            f"- Worktree: {root / 'tidepool' / '.brigade' / 'worktrees' / 'T7'}, on the branch feature/T7-tide-table,"
            " left as it stands, off the head of integration/M4: its head failed `make test`;"
            " repair those failures first, and do not rebase the branch.\n"
            "\n"
            "@TASK.T7 reads differently on integration/M4 than in the corpus of the worktree;"
            " that reading is more recent and prevails:\n"
            "\n"
            "```\n"
            "TASK T7\n"
            "\tTITLE Tide table\n"
            "\tTYPE feat\n"
            "\tMILESTONE @MILESTONE.M4\n"
            "\tSTATUS todo\n"
            "\tSPEC the tides follow the moon\n"
            "```\n",
        )

    def test_should_leave_the_brief_as_it_was_when_the_task_reads_the_same_on_the_wave_branch(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        runtime = self._create_runtime(root, BRANCH_OFF_THE_WAVE_BRANCH, T7_AS_IN_THE_WORKTREE)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            (root / "state" / "briefs" / "tidepool_w16-T7.md").read_text(encoding="utf-8"),
            "Deliver @TASK.T7 of @PROJECT.tidepool, in the wave tidepool_w16.\n"
            "\n"
            "- Base branch: integration/M4.\n"
            f"- Worktree: {root / 'tidepool' / '.brigade' / 'worktrees' / 'T7'}, on the branch feature/T7-tide-table,"
            " left as it stands, off the head of integration/M4: its head failed `make test`;"
            " repair those failures first, and do not rebase the branch.\n",
        )

    def test_should_read_no_task_on_the_wave_branch_for_a_branch_descending_from_it(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        runtime = self._create_runtime(root, BRANCH_DESCENDING_FROM_THE_WAVE_BRANCH, T7_RULED_ON_THE_WAVE_BRANCH)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            (root / "state" / "briefs" / "tidepool_w16-T7.md").read_text(encoding="utf-8"),
            "Deliver @TASK.T7 of @PROJECT.tidepool, in the wave tidepool_w16.\n"
            "\n"
            "- Base branch: integration/M4.\n"
            f"- Worktree: {root / 'tidepool' / '.brigade' / 'worktrees' / 'T7'}, on the branch feature/T7-tide-table,"
            " cut from the head of integration/M4.\n",
        )


ACCEPTED_REPORT = (
    'schema_version = 1\nname = "usage-report"\ndescription = "the usage report"\nparams = []\n'
    'max_wall = 30\n[[steps]]\nkind = "command"\nargv = ["make", "report"]\n'
)
REFUSED_REPORT = (
    'schema_version = 1\nname = "usage-report"\ndescription = "a step no order runs"\nparams = []\n'
    'max_wall = 30\n[[steps]]\nkind = "op"\nop = "merge"\n'
)


UNDECLARED_REPORT = (
    'schema_version = 1\nname = "usage-report"\ndescription = "a param no order fills"\nparams = []\n'
    'max_wall = 30\n[[steps]]\nkind = "command"\nargv = ["make", "{foo}"]\n'
)
ACCEPTED_AUDIT = (
    'schema_version = 1\nname = "audit"\ndescription = "the audit"\nparams = []\n'
    'max_wall = 30\n[[steps]]\nkind = "command"\nargv = ["make", "audit"]\n'
)
GATED_REPORT = (
    'schema_version = 1\nname = "usage-report"\ndescription = "a gate before the report"\nparams = []\n'
    'max_wall = 30\n[[steps]]\nkind = "gate"\npreflight = "nightly-gate"\n'
)
NOT_UTF_8 = b'name = "\xff"\n'
HOURLY_PARKED_ON_ITS_RECIPE = OrderParked(
    project="oak",
    kind="usage-report",
    order="hourly",
    run=None,
    step=None,
    reason="schema: steps[0].kind is 'op', not one of collect, command, gate, judge, output",
)


class TickServingAnOrderOfARefusedRecipeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        self.spawn = SpawnRecorderDouble()
        self.recipe = self.root / "config" / "recipes" / "usage-report.toml"
        self.recipe.parent.mkdir()
        order = (("RECIPE", "usage-report"), ("PROJECT", "@PROJECT.oak"), ("EVERY", "1h"), ("STATUS", "active"))
        oak = (("PATH", str(self.root / "oak")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        self.corpus = {"PROJECT": {"oak": oak}, "STUDY": PAUSED_BUILT_IN_STUDIES, "ORDER": {"hourly": order}}

    def tick(self, minutes: int, spawn_process=None) -> None:
        runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(self.corpus, MACHINE_OUTPUTS),
            spawn_process=spawn_process or self.spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
            now=FIXED_NOW + timedelta(minutes=minutes),
        )
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

    def read_signal(self) -> Signal:
        (signal,) = read_inbox(self.root / "state", FIXED_NOW)
        return signal

    def test_should_park_a_due_order_once_over_two_ticks_with_one_signal(self):
        # Arrange
        self.recipe.write_text(REFUSED_REPORT, encoding="utf-8")

        # Act
        self.tick(minutes=0)
        self.tick(minutes=5)

        # Assert
        self.assertEqual(
            read_ledger(self.root / "state").entries,
            (
                LedgerEntry(instant=FIXED_NOW, event=HOURLY_PARKED_ON_ITS_RECIPE),
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=InboxRecorded(
                        fingerprint="order_parked:hourly:20261019T090000Z", kind="order_parked", project="oak"
                    ),
                ),
            ),
        )
        self.assertEqual(self.read_signal().count, 1)
        self.assertEqual(self.spawn.argvs, [])

    def test_should_park_a_due_order_whose_recipe_names_a_param_it_does_not_declare(self):
        # Arrange
        self.recipe.write_text(UNDECLARED_REPORT, encoding="utf-8")

        # Act
        self.tick(minutes=0)

        # Assert
        parked, _ = read_ledger(self.root / "state").entries
        self.assertEqual(
            parked.event,
            dataclasses.replace(HOURLY_PARKED_ON_ITS_RECIPE, reason="steps[0]: {foo} names no param of the recipe"),
        )
        self.assertEqual(self.spawn.argvs, [])

    def test_should_park_a_due_order_whose_gate_names_a_preflight_lacking_its_title_and_launch_the_others(self):
        # Arrange
        self.recipe.write_text(GATED_REPORT, encoding="utf-8")
        self.recipe.with_name("audit.toml").write_text(ACCEPTED_AUDIT, encoding="utf-8")
        self.corpus["PREFLIGHT"] = {"nightly_gate": (("CHECK", "coverage"),)}
        self.corpus["ORDER"]["nightly"] = (
            ("RECIPE", "audit"),
            ("PROJECT", "@PROJECT.oak"),
            ("EVERY", "1h"),
            ("STATUS", "active"),
        )

        # Act
        self.tick(minutes=0)

        # Assert
        self.assertEqual(self.spawn.argvs, [("order", "run", "nightly", "--run-id", ANY)])
        parked = read_ledger(self.root / "state").entries[0]
        self.assertEqual(
            parked.event,
            dataclasses.replace(
                HOURLY_PARKED_ON_ITS_RECIPE, reason="steps[0]: @PREFLIGHT.nightly_gate lacks its TITLE"
            ),
        )

    def test_should_fail_the_launch_of_an_order_whose_recipe_cannot_be_decoded_and_launch_the_others(self):
        # Arrange
        self.recipe.write_text(ACCEPTED_REPORT, encoding="utf-8")
        recipe_of_oak = self.root / "oak" / ".brigade" / "recipes" / "usage-report.toml"
        recipe_of_oak.parent.mkdir(parents=True)
        recipe_of_oak.write_bytes(NOT_UTF_8)
        for project in ("oak", "elm"):
            self.corpus["PROJECT"][project] = (
                ("PATH", str(self.root / project)),
                ("MAIN", "main"),
                ("FORGE", "none"),
                ("MODE", "none"),
                ("STATUS", "paused"),
            )
        self.corpus["ORDER"]["nightly"] = (
            ("RECIPE", "usage-report"),
            ("PROJECT", "@PROJECT.elm"),
            ("EVERY", "1h"),
            ("STATUS", "active"),
        )

        # Act
        self.tick(minutes=0)

        # Assert
        self.assertEqual(self.spawn.argvs, [("order", "run", "nightly", "--run-id", ANY)])
        failed, launched = read_ledger(self.root / "state").entries
        self.assertEqual(launched.event.order, "nightly")
        self.assertIn(f"{recipe_of_oak}: is not TOML: ", failed.event.error)

    def test_should_launch_the_order_on_its_corrected_recipe_and_dismiss_its_signal(self):
        # Arrange
        self.recipe.write_text(REFUSED_REPORT, encoding="utf-8")
        self.tick(minutes=0)
        self.recipe.write_text(ACCEPTED_REPORT, encoding="utf-8")

        # Act
        self.tick(minutes=5)

        # Assert
        self.assertEqual(self.spawn.argvs, [("order", "run", "hourly", "--run-id", ANY)])
        record = json.loads(next((self.root / "state" / "runs").glob("*/order.json")).read_text(encoding="utf-8"))
        self.assertEqual(record["recipe"]["steps"], [{"kind": "command", "argv": ["make", "report"]}])
        self.assertEqual(self.read_signal().status, "dismissed")

    def test_should_keep_waiting_while_the_corrected_file_is_no_toml(self):
        # Arrange
        self.recipe.write_text(REFUSED_REPORT, encoding="utf-8")
        self.tick(minutes=0)
        self.recipe.write_text("steps = [", encoding="utf-8")

        # Act
        self.tick(minutes=5)

        # Assert
        self.assertEqual(self.spawn.argvs, [])
        self.assertEqual(self.read_signal().status, "new")

    def test_should_start_no_run_of_a_recipe_refused_since_the_tick_read_it(self):
        # Arrange
        self.recipe.write_text(ACCEPTED_REPORT, encoding="utf-8")
        self.corpus["ORDER"]["nightly"] = self.corpus["ORDER"]["hourly"]

        def spawn_then_break_the_recipe(request):
            self.recipe.write_text(REFUSED_REPORT, encoding="utf-8")
            return self.spawn.spawn(request)

        # Act
        self.tick(minutes=0, spawn_process=spawn_then_break_the_recipe)

        # Assert
        self.assertEqual(self.spawn.argvs, [("order", "run", "hourly", "--run-id", ANY)])
        launched, failed, parked, _ = read_ledger(self.root / "state").entries
        self.assertEqual(launched.event.order, "hourly")
        self.assertEqual(
            failed.event.error,
            "brigade recipe lint refuses the recipe usage-report: "
            "schema: steps[0].kind is 'op', not one of collect, command, gate, judge, output",
        )
        self.assertEqual(parked.event, dataclasses.replace(HOURLY_PARKED_ON_ITS_RECIPE, order="nightly"))


class TickLaunchingAStudyTest(unittest.TestCase):
    def test_should_launch_a_study_whose_schedule_is_due(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        spawn = SpawnRecorderDouble()
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=create_machine_double(
                {"STUDY": {"health": HEALTH_STUDY, **PAUSED_BUILT_IN_STUDIES}}, MACHINE_OUTPUTS
            ),
            spawn_process=spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(spawn.argvs, [("order", "run", "health", "--run-id", ANY)])

    def test_should_launch_an_order_whose_schedule_is_due_in_a_run_directory_of_its_own(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        spawn = SpawnRecorderDouble()
        hourly = (("RECIPE", "usage-report"), ("PROJECT", "@PROJECT.oak"), ("EVERY", "1h"), ("STATUS", "active"))
        oak = (("PATH", str(root / "oak")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        (root / "config" / "recipes").mkdir()
        (root / "config" / "recipes" / "usage-report.toml").write_text(
            'schema_version = 1\nname = "usage-report"\ndescription = "the usage report"\nparams = []\n'
            'max_wall = 30\n[[steps]]\nkind = "command"\nargv = ["make", "report"]\n',
            encoding="utf-8",
        )
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=create_machine_double(
                {"PROJECT": {"oak": oak}, "STUDY": PAUSED_BUILT_IN_STUDIES, "ORDER": {"hourly": hourly}},
                MACHINE_OUTPUTS,
            ),
            spawn_process=spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(spawn.argvs, [("order", "run", "hourly", "--run-id", ANY)])
        self.assertEqual(spawn.cwds, [str(root / "config")])
        run_id = spawn.argvs[0][4]
        self.assertEqual(
            read_ledger(root / "state").entries,
            (
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=OrderStarted(project="oak", kind="usage-report", order="hourly", run=run_id),
                ),
            ),
        )

    def test_should_stop_a_live_order_run_past_the_max_wall_of_its_recipe_and_park_its_order(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        signals = []
        hourly = (("RECIPE", "usage-report"), ("PROJECT", "@PROJECT.oak"), ("EVERY", "1h"), ("STATUS", "active"))
        oak = (("PATH", str(root / "oak")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        live_run = root / "state" / "runs" / "20261019T082800Z-aaaaaa"
        live_run.mkdir(parents=True)
        (live_run / "order.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "order": {"name": "hourly", "project": "oak"},
                    "recipe": {"name": "usage-report", "max_wall": 30, "steps": [{"kind": "command"}]},
                }
            ),
            encoding="utf-8",
        )
        os.utime(live_run / "order.json", ((FIXED_NOW - timedelta(minutes=31)).timestamp(),) * 2)
        record_run_pid(live_run, os.getpid())
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=create_machine_double(
                {"PROJECT": {"oak": oak}, "STUDY": PAUSED_BUILT_IN_STUDIES, "ORDER": {"hourly": hourly}},
                MACHINE_OUTPUTS,
            ),
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
            signal_process=lambda pid, sent: signals.append((pid, sent)),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(signals, [(os.getpid(), signal.SIGTERM)])
        self.assertEqual(
            read_ledger(root / "state").entries[-2].event,
            OrderParked(
                project="oak",
                kind="usage-report",
                order="hourly",
                run="20261019T082800Z-aaaaaa",
                step="1-command",
                reason="the run passed the max_wall of 30 minutes of the recipe usage-report",
            ),
        )

    def test_should_launch_the_built_in_studies_on_a_machine_that_never_ran_them(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        spawn = SpawnRecorderDouble()
        no_recorded_study = {}
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=create_machine_double(no_recorded_study, MACHINE_OUTPUTS),
            spawn_process=spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            spawn.argvs,
            [("order", "run", "mine_transcripts", "--run-id", ANY), ("order", "run", "triage", "--run-id", ANY)],
        )

    def test_should_launch_the_built_in_scans_of_a_registered_project_on_a_machine_that_never_ran_them(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        spawn = SpawnRecorderDouble()
        oak = (("PATH", str(root / "oak")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=create_machine_double(
                {"PROJECT": {"oak": oak}, "STUDY": {"triage": PAUSED_TRIAGE, "mine_transcripts": PAUSED_TRIAGE}},
                MACHINE_OUTPUTS,
            ),
            spawn_process=spawn.spawn,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            spawn.argvs,
            [
                ("order", "run", "corpus_fmt_oak", "--run-id", ANY),
                ("order", "run", "corpus_lint_oak", "--run-id", ANY),
                ("order", "run", "stale_branches_oak", "--run-id", ANY),
                ("order", "run", "worktrees_oak", "--run-id", ANY),
            ],
        )


NO_REQUIRED_CHECK: list[str] = []
BEHIND_PULL_REQUEST = {**GREEN_PULL_REQUEST, "behind": True}
REBASED_HEAD = "9a9a9a9"
REBASED_PULL_REQUEST = {**OPEN_PULL_REQUEST, "head": REBASED_HEAD, "checks": [{"name": "ci", "conclusion": "pending"}]}
REBASE_ONTO_THE_WAVE_BRANCH = ("git", "rebase", "--fork-point", "origin/integration/M4")
FETCH_OF_THE_WAVE_BRANCH = ("git", "fetch", "--quiet", "origin", "integration/M4")
CLI_BOUND_TO_A_FORGE_ACCOUNT = '[forge_accounts]\ncli = "tidepool-cli"\n'
ENVIRONMENT_OF_THE_CLI_ACCOUNT = {"GH_TOKEN": "t0k3n"}
REBASE_OUTPUTS = {
    **MACHINE_ANSWERS,
    REBASE_ONTO_THE_WAVE_BRANCH: ProcessAnswer(),
    ("git", "rebase", "--abort"): ProcessAnswer(),
    ("git", "rev-parse", "HEAD"): ProcessAnswer(stdout=f"{REBASED_HEAD}\n"),
    ("git", "push"): ProcessAnswer(),
}
CONFLICTING_REBASE = ProcessAnswer(exit_code=1, stderr="CONFLICT (content): Merge conflict in src/tides.py")
OUTPUTS_OF_A_REBASE_STOPPED_ON_A_CONFLICT = {
    **REBASE_OUTPUTS,
    REBASE_ONTO_THE_WAVE_BRANCH: CONFLICTING_REBASE,
    ("git", "rev-parse", "--quiet", "--verify", "REBASE_HEAD"): ProcessAnswer(stdout="f02da32\n"),
}
OUTPUTS_OF_A_REBASE_OF_A_WORKTREE_HOLDING_CHANGES = {
    **REBASE_OUTPUTS,
    ("git", "status", "--porcelain", "--untracked-files=no"): ProcessAnswer(stdout=" M src/tides.py\n"),
    ("git", "diff", "--cached", "--quiet"): ProcessAnswer(exit_code=STAGED_CHANGES_FOUND),
    GIT_COMMIT: ProcessAnswer(),
}
LEDGER_OF_A_TASK_IN_VERIFYING = [
    CUT_OF_M4_ON_THE_WAVE_BRANCH,
    WAVE_STARTED,
    TASK_PR_OPENED,
    TASK_PREFLIGHTED_AT_THE_HEAD,
    _record_task_state("verifying"),
]
LEDGER_OF_A_TASK_PAST_ITS_ROUNDS = [
    *LEDGER_OF_A_TASK_IN_VERIFYING,
    _record_task_state("fixing"),
    _record_task_state("fixing"),
    _record_task_state("verifying"),
]


FORGE_OF_NO_GITHUB = "forgejo"


def _red_check_run_at(head: str, branch: str) -> dict:
    return {
        "pull_request": None,
        "branch": branch,
        "head": head,
        "name": "ci / tests",
        "conclusion": "failure",
        "link": "https://forge.example/tidepool/runs/7",
    }


class RedBranchForgeDouble:
    def __init__(self, forge: object, branch: str):
        self.forge = forge
        self.branch = branch

    def __getattr__(self, name: str):
        return getattr(self.forge, name)

    def list_check_runs(self, request: dict, runtime) -> dict:
        if request["branch"] == self.branch:
            return {"schema_version": 1, "check_runs": [_red_check_run_at(WAVE_HEAD, self.branch)]}
        return self.forge.list_check_runs(request, runtime)

    def read_job_steps(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "steps": None}


def _serve_the_forge_double_as(forge_name: str, resolve_plugin):
    def resolve(kind: str, name: str, **options):
        if kind != "forge":
            return resolve_plugin(kind, name, **options)
        if name != forge_name:
            raise AssertionError(f"the command resolved the forge plugin {name}")
        return resolve_plugin(kind, "github", **options)

    return resolve


class RequiringForgeDouble:
    def __init__(self, forge: object, required: list[str]):
        self.forge = forge
        self.required = required

    def __getattr__(self, name: str):
        return getattr(self.forge, name)

    def list_required_checks(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "checks": self.required}

    def read_running_jobs(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "running": False}


class RebasingForgeDouble(ForgeWithNothingToCollectDouble):
    def __init__(self, found: list[dict]):
        self.found = found

    def find_pull_request(self, request: dict, runtime) -> dict:
        pull_request = self.found[0] if len(self.found) == 1 else self.found.pop(0)
        return {"schema_version": 1, "pull_request": pull_request}

    def describe_account(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "login": "tidepool-cli"}

    def read_login_environment(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "environment": ENVIRONMENT_OF_THE_CLI_ACCOUNT}


class TickRebasingATaskBehindTheWaveBranchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.worktree.mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        self.lock_free_at_the_rebase = []
        self.environments_of_the_fetch = []
        write_commit_checks(self.root, WAVE_HEAD, PASSED)

    def _create_runtime(
        self,
        outputs: dict,
        found: list[dict],
        forge_name: str = "github",
        red_branch: str | None = None,
        required: list[str] = NO_REQUIRED_CHECK,
    ) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", forge_name))},
            "TASK": {"T7": TASK_DELIVERED, "T8": TASK_DELIVERED},
        }
        self.machine = ScriptedProcessRunner(outputs, fallback=create_corpus_double(corpus))
        forge = RequiringForgeDouble(RebasingForgeDouble(found), required)
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_the_worktree_at_its_addition(self._observe_the_lock(self.machine.run)),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_serve_the_forge_double_as(
                forge_name,
                _resolve_the_collectors_beside(
                    create_plugin_resolution(TURN_COUNTING_PROBE, RedBranchForgeDouble(forge, red_branch)), self.root
                ),
            ),
        )

    def _observe_the_lock(self, run_process):
        def run(request):
            if request.argv == FETCH_OF_THE_WAVE_BRANCH:
                self.environments_of_the_fetch.append(request.environment)
            if request.argv == REBASE_ONTO_THE_WAVE_BRANCH:
                lock = self.root / "state" / "locks" / "worktrees-tidepool.lock"
                with contextlib.ExitStack() as stack:
                    lock.parent.mkdir(parents=True, exist_ok=True)
                    lock_file = stack.enter_context(lock.open("a", encoding="utf-8"))
                    try:
                        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        self.lock_free_at_the_rebase.append(True)
                    except BlockingIOError:
                        self.lock_free_at_the_rebase.append(False)
            return run_process(request)

        return run

    def _read_events(self) -> list[dict]:
        return list(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_rebase_nothing_while_the_head_of_the_wave_branch_is_red(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST])

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(select_argvs_opening_on(self.machine.argvs, GIT_REBASE, GIT_PUSH), [])

    def test_should_name_the_red_wave_branch_holding_the_catch_up_on_stderr(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST])
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            "brigade tick: the catch-up of @TASK.T7 waits: integration/M4 is red at 8885daa, `make test` failed\n",
            errors.getvalue(),
        )

    def test_should_keep_the_catch_up_among_the_acts_held(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST])

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            read_sleep_record(self.root / "state" / "sleep.json").holds,
            ("integration/M4 is red at 8885daa, `make test` failed, which holds @TASK.T7 of tidepool",),
        )

    def test_should_rebase_no_task_a_required_check_never_started_on_and_signal_the_check(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST], required=["ci", "lint"])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertNotIn(REBASE_ONTO_THE_WAVE_BRANCH, self.machine.argvs)
        [signal] = read_inbox(self.root / "state", FIXED_NOW)
        self.assertEqual(signal.fingerprint, "missing_check:tidepool:lint")

    def test_should_dismiss_the_signal_of_a_check_never_started_once_the_forge_requires_it_no_more(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        blocked = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST], required=["ci", "lint"])
        COMMAND.run(Namespace(log_file=None, mode="once"), blocked)
        corrected = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST], required=["ci"])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), corrected)

        # Assert
        [signal] = read_inbox(self.root / "state", FIXED_NOW)
        self.assertEqual(signal.status, "dismissed")

    def test_should_hold_the_catch_up_on_the_check_runs_the_forge_of_the_project_lists(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        (self.root / "state" / "commit-checks" / "tidepool" / f"{WAVE_HEAD}.json").unlink()
        runtime = self._create_runtime(
            REBASE_OUTPUTS, [BEHIND_PULL_REQUEST], forge_name=FORGE_OF_NO_GITHUB, red_branch="integration/M4"
        )
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            "brigade tick: the catch-up of @TASK.T7 waits: integration/M4 is red at 8885daa, `ci / tests` failed\n",
            errors.getvalue(),
        )

    def test_should_name_in_the_dry_run_the_check_runs_the_forge_of_the_project_lists_holding_the_catch_up(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        (self.root / "state" / "commit-checks" / "tidepool" / f"{WAVE_HEAD}.json").unlink()
        runtime = self._create_runtime(
            REBASE_OUTPUTS, [BEHIND_PULL_REQUEST], forge_name=FORGE_OF_NO_GITHUB, red_branch="integration/M4"
        )

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertIn(
            {
                "action": "RebaseTask",
                "project": "tidepool",
                "wave": "tidepool_w16",
                "branch": "integration/M4",
                "task": "T7",
                "task_branch": "feature/T7-tide-table",
                "pr": 42,
                "worktree": str(self.worktree),
                "head": WAVE_HEAD,
                "holds_uncommitted_changes": False,
                "on_fallback": False,
                "waits": f"integration/M4 is red at {WAVE_HEAD}, `ci / tests` failed",
            },
            document["decisions"],
        )

    def test_should_launch_one_run_repairing_the_red_wave_branch_holding_the_catch_up(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST])

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "branch=integration/M4",
                    f"head={WAVE_HEAD}",
                    "--slot",
                    "rebase",
                    "--cwd",
                    ANY,
                    "--project",
                    "tidepool",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_launch_one_run_repairing_the_red_wave_branch_two_catch_ups_wait_on(self):
        # Arrange
        write_ledger(
            self.root,
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {**WAVE_STARTED, "tasks": ["T7", "T8"]},
                TASK_PR_OPENED,
                {**TASK_PR_OPENED, "task": "T8", "branch": "feature/T8-tide-chart", "pr": 43},
                TASK_PREFLIGHTED_AT_THE_HEAD,
                {**TASK_PREFLIGHTED_AT_THE_HEAD, "task": "T8", "pr": 43},
                _record_task_state("verifying"),
                {**_record_task_state("verifying"), "task": "T8"},
            ],
        )
        write_commit_checks(self.root, WAVE_HEAD, FAILED)
        (self.repository / ".brigade" / "worktrees" / "T8").mkdir(parents=True)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST])
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "branch=integration/M4",
                    f"head={WAVE_HEAD}",
                    "--slot",
                    "rebase",
                    "--cwd",
                    ANY,
                    "--project",
                    "tidepool",
                    "--run-id",
                    ANY,
                )
            ],
        )
        self.assertIn(
            "brigade tick: the catch-up of @TASK.T8 waits: integration/M4 is red at 8885daa, `make test` failed\n",
            errors.getvalue(),
        )

    def test_should_rebase_the_task_branch_in_its_worktree_and_push_it_with_a_lease_on_its_head(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, GIT_REBASE, GIT_PUSH),
            [
                REBASE_ONTO_THE_WAVE_BRANCH,
                (
                    "git",
                    "push",
                    "--quiet",
                    "--force-with-lease=feature/T7-tide-table:8885daa",
                    "origin",
                    "HEAD:feature/T7-tide-table",
                ),
            ],
        )

    def test_should_stage_nothing_in_a_worktree_holding_no_uncommitted_change_before_rebasing_it(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, GIT_ADD, GIT_COMMIT, GIT_REBASE),
            [REBASE_ONTO_THE_WAVE_BRANCH],
        )

    def test_should_record_the_rebase_with_both_heads_and_the_login_of_the_push_and_send_the_task_to_its_preflight(
        self,
    ):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events(),
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.rebased",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "before": "8885daa",
                    "after": "9a9a9a9",
                    "login": "tidepool-cli",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "pr_open",
                },
            ],
        )

    def test_should_rebase_under_the_lock_of_the_worktrees_of_the_project(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self.lock_free_at_the_rebase, [False])

    def test_should_fetch_the_wave_branch_as_the_forge_account_of_the_cli(self):
        # Arrange
        (self.root / "config" / "config.toml").write_text(
            CLIENT_AND_DOCUMENT_CONFIGURATION + CLI_BOUND_TO_A_FORGE_ACCOUNT, encoding="utf-8"
        )
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(REBASE_OUTPUTS, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.environments_of_the_fetch,
            [ENVIRONMENT_OF_THE_CLI_ACCOUNT, ENVIRONMENT_OF_THE_CLI_ACCOUNT, ENVIRONMENT_OF_THE_CLI_ACCOUNT],
        )

    def test_should_launch_the_rebase_slot_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        serve_from_the_fallback(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(OUTPUTS_OF_A_REBASE_STOPPED_ON_A_CONFLICT, [BEHIND_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_abort_a_conflicting_rebase_and_launch_the_rebase_slot_in_fixing(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        runtime = self._create_runtime(OUTPUTS_OF_A_REBASE_STOPPED_ON_A_CONFLICT, [BEHIND_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, GIT_REBASE, GIT_PUSH),
            [REBASE_ONTO_THE_WAVE_BRANCH, ("git", "rebase", "--abort")],
        )
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )
        self.assertEqual(
            self._read_events(),
            [
                CUT_OF_M4_ON_THE_WAVE_BRANCH,
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T09:00:00Z",
                    "event": "wave.started",
                    "wave": "tidepool_w16",
                    "project": "tidepool",
                    "branch": "integration/M4",
                    "tasks": ["T7"],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T11:00:00Z",
                    "event": "task.pr_opened",
                    "project": "tidepool",
                    "task": "T7",
                    "wave": "tidepool_w16",
                    "branch": "feature/T7-tide-table",
                    "pr": 42,
                    "login": "tidepool-bot",
                },
                {
                    "schema_version": 2,
                    "ts": "2026-10-18T11:30:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "pr": 42,
                    "head": "8885daa",
                    "checks": [],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-18T10:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "fixing",
                },
            ],
        )

    def test_should_launch_the_rebase_slot_on_a_conflict_whatever_the_repair_rounds_spent(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_PAST_ITS_ROUNDS)
        runtime = self._create_runtime(OUTPUTS_OF_A_REBASE_STOPPED_ON_A_CONFLICT, [BEHIND_PULL_REQUEST])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "rebase-on-base",
                    "pr=42",
                    "task=@TASK.T7",
                    "--slot",
                    "rebase",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_commit_the_uncommitted_changes_of_a_task_past_its_rounds_before_rebasing_it(self):
        # Arrange
        write_ledger(self.root, LEDGER_OF_A_TASK_PAST_ITS_ROUNDS)
        runtime = self._create_runtime(
            OUTPUTS_OF_A_REBASE_OF_A_WORKTREE_HOLDING_CHANGES, [BEHIND_PULL_REQUEST, REBASED_PULL_REQUEST]
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, GIT_ADD, GIT_COMMIT, GIT_REBASE, GIT_PUSH),
            [
                ("git", "add", "--", "."),
                (
                    "git",
                    "commit",
                    "--quiet",
                    "-m",
                    "chore(tick): keep the changes of @TASK.T7 left uncommitted before its rebase",
                ),
                REBASE_ONTO_THE_WAVE_BRANCH,
                (
                    "git",
                    "push",
                    "--quiet",
                    "--force-with-lease=feature/T7-tide-table:8885daa",
                    "origin",
                    "HEAD:feature/T7-tide-table",
                ),
            ],
        )


ONE_FORGE_ATTEMPT = "forge_attempts = 1\n"
CLI_BOUND_TO_A_TOKENLESS_ACCOUNT = '[forge_accounts]\ncli = "tidepool-tokenless"\n'
NO_TOKEN = None


def create_forge_of_the_cli(found: dict | None, environment: dict | None) -> ForgeDouble:
    return ForgeDouble(
        {
            "find_pull_request": lambda request: {"schema_version": 1, "pull_request": found},
            "read_login_environment": lambda request: {"schema_version": 1, "environment": environment},
            "list_check_runs": lambda request: {"schema_version": 1, "check_runs": []},
            "list_review_threads": lambda request: {"schema_version": 1, "threads": []},
            "list_pull_requests": lambda request: {"schema_version": 1, "pull_requests": []},
        }
    )


class TickReadingAsTheForgeAccountOfTheCliTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"

    def _create_runtime(self, binding: str, forge: ForgeDouble, project_forge: str) -> Runtime:
        (self.root / "config" / "config.toml").write_text(
            CLIENT_AND_DOCUMENT_CONFIGURATION + ONE_FORGE_ATTEMPT + binding, encoding="utf-8"
        )
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", project_forge))},
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, MACHINE_OUTPUTS),
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def test_should_read_the_pull_request_of_a_running_task_as_the_login_of_the_key_cli(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running")])
        forge = create_forge_of_the_cli(OPEN_PULL_REQUEST, ENVIRONMENT_OF_THE_CLI_ACCOUNT)
        runtime = self._create_runtime(CLI_BOUND_TO_A_FORGE_ACCOUNT, forge, "github")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            forge.list_requests("find_pull_request"),
            [
                {
                    "schema_version": 1,
                    "repository": str(self.repository),
                    "branch": "feature/T7-tide-table",
                    "environment": {"GH_TOKEN": "t0k3n"},
                },
                {
                    "schema_version": 1,
                    "repository": str(self.repository),
                    "branch": "integration/M4",
                    "environment": {"GH_TOKEN": "t0k3n"},
                },
            ],
        )

    def test_should_read_the_token_of_the_login_of_the_key_cli_once_per_tick(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running")])
        forge = create_forge_of_the_cli(OPEN_PULL_REQUEST, ENVIRONMENT_OF_THE_CLI_ACCOUNT)
        runtime = self._create_runtime(CLI_BOUND_TO_A_FORGE_ACCOUNT, forge, "github")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            forge.list_requests("read_login_environment"), [{"schema_version": 1, "login": "tidepool-cli"}]
        )

    def test_should_stop_on_the_login_of_the_key_cli_without_a_token(self):
        # Arrange
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running")])
        forge = create_forge_of_the_cli(OPEN_PULL_REQUEST, NO_TOKEN)
        runtime = self._create_runtime(CLI_BOUND_TO_A_TOKENLESS_ACCOUNT, forge, "github")

        # Act
        with self.assertRaises(BrigadeError) as raised:
            COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            str(raised.exception), "gh printed no token for the login tidepool-tokenless, bound to cli, after 1 attempt"
        )

    def test_should_decide_the_wave_of_a_project_without_a_forge_with_no_token_for_the_login_of_the_key_cli(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED])
        forge = create_forge_of_the_cli(NO_PULL_REQUEST, NO_TOKEN)
        runtime = self._create_runtime(CLI_BOUND_TO_A_TOKENLESS_ACCOUNT, forge, "none")

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {
                    "action": "LaunchTask",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "branch": "integration/M4",
                    "task": "T7",
                    "task_branch": "feature/T7-tide-table",
                    "pull_request_checks": None,
                    "on_fallback": False,
                }
            ],
        )


FAILED_BUILD_OF_OAK = {
    "pull_request": None,
    "branch": "main",
    "head": "4567def",
    "name": "build",
    "conclusion": "failure",
    "link": None,
}


class CheckRunsForgeDouble:
    def __init__(self, failing_repository: str):
        self.failing_repository = failing_repository

    def list_check_runs(self, request: dict, runtime) -> dict:
        if request["repository"] == self.failing_repository:
            raise CommandFailed(("gh", "api", "graphql"), 1, "HTTP 502")
        return {"schema_version": 1, "check_runs": [FAILED_BUILD_OF_OAK]}

    def read_job_steps(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "steps": None}

    def list_pull_requests(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_requests": []}


class TickRecordingTheFailingCheckRunsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        no_ledger_lines: list[dict] = []
        write_ledger(self.root, no_ledger_lines)
        (self.root / "cache" / "refs" / "elm" / WAVE_HEAD).mkdir(parents=True)
        (self.root / "cache" / "refs" / "oak" / WAVE_HEAD).mkdir(parents=True)
        self.signals = self.root / "state" / "inbox" / "signals.jsonl"
        self.signals.parent.mkdir(parents=True)
        self.signals.write_text("", encoding="utf-8")
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {
                "elm": (("PATH", "/srv/elm"), ("MAIN", "main"), ("FORGE", "github"), ("STATUS", "active")),
                "oak": (("PATH", "/srv/oak"), ("MAIN", "main"), ("FORGE", "github"), ("STATUS", "active")),
            },
        }
        paths = create_test_paths(self.root)
        self.runtime = create_test_runtime(
            paths,
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, ("git", "ls-remote"): ""}),
            resolve_plugin=create_plugin_resolver(
                {
                    ("forge", "github"): CheckRunsForgeDouble(failing_repository="/srv/elm"),
                    ("collector", "check-runs"): resolve_collector("check-runs", locate_collectors(self.root, paths)),
                    ("collector", "pr-threads"): resolve_collector("pr-threads", locate_collectors(self.root, paths)),
                }
            ),
        )

    def test_should_record_the_failing_check_runs_of_an_active_project_in_the_inbox(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            list(map(json.loads, self.signals.read_text(encoding="utf-8").splitlines())),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "recorded",
                    "kind": "check_run",
                    "project": "oak",
                    "fingerprint": "cr:oak:main:build:4567def",
                    "evidence": {
                        "pull_request": None,
                        "branch": "main",
                        "head": "4567def",
                        "name": "build",
                        "conclusion": "failure",
                        "link": None,
                        "first_failing_step": None,
                    },
                }
            ],
        )

    def test_should_record_the_forge_error_of_a_project_in_the_outcome_of_the_tick_and_serve_the_others(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            list(map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text().splitlines())),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "tick.action_failed",
                    "action": "CollectCheckRuns",
                    "project": "elm",
                    "wave": None,
                    "task": None,
                    "milestone": None,
                    "branch": None,
                    "order": None,
                    "study": None,
                    "worktree": None,
                    "run": None,
                    "segment": None,
                    "error": "collector check-runs exited 1\ngh api graphql exited 1: HTTP 502",
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "inbox.recorded",
                    "fingerprint": "cr:oak:main:build:4567def",
                    "kind": "check_run",
                    "project": "oak",
                },
            ],
        )

    def test_should_count_the_collection_of_each_project_among_the_actions_of_the_tick(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "mode": "once",
                "ts": "2026-10-19T09:00:00Z",
                "duration_ms": ANY,
                "actions_applied": 3,
                "actions_failed": 1,
                "heartbeat": str(self.root / "state" / "tick.json"),
                "merge_commands": [],
            },
        )


FAILED_PREVIEW_OF_OAK = {**FAILED_BUILD_OF_OAK, "name": "preview", "completed_at": "2026-10-19T08:00:00Z"}
PASSED_PREVIEW_OF_OAK = {
    **FAILED_PREVIEW_OF_OAK,
    "head": "89abcde",
    "conclusion": "success",
    "completed_at": "2026-10-19T08:30:00Z",
}
FOLLOWING_OF_OAK_FAILED = {
    "schema_version": 1,
    "ts": "2026-10-19T08:50:00Z",
    "event": "tick.action_failed",
    "action": "FollowCheckRuns",
    "project": "oak",
    "wave": None,
    "task": None,
    "milestone": None,
    "branch": None,
    "order": None,
    "study": None,
    "worktree": None,
    "run": None,
    "segment": None,
    "error": "gh: HTTP 502",
}


class TickFollowingTheCheckRunsOfAProjectTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        no_ledger_lines: list[dict] = []
        write_ledger(self.root, no_ledger_lines)
        (self.root / "cache" / "refs" / "oak" / WAVE_HEAD).mkdir(parents=True)

    def _create_runtime(self, required: list[str], check_runs: list[dict], status: str = "active") -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"oak": (("PATH", "/srv/oak"), ("MAIN", "main"), ("FORGE", "github"), ("STATUS", status))},
        }
        forge = create_required_checks_forge(
            {"main": required},
            list_check_runs={"schema_version": 1, "check_runs": check_runs},
            read_job_steps={"schema_version": 1, "steps": None},
            list_pull_requests={"schema_version": 1, "pull_requests": []},
        )
        paths = create_test_paths(self.root)
        return create_test_runtime(
            paths,
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, ("git", "ls-remote"): ""}),
            resolve_plugin=create_plugin_resolver(
                {
                    ("forge", "github"): forge,
                    ("collector", "check-runs"): resolve_collector("check-runs", locate_collectors(self.root, paths)),
                    ("collector", "pr-threads"): resolve_collector("pr-threads", locate_collectors(self.root, paths)),
                }
            ),
        )

    def _tick(self, required: list[str], check_runs: list[dict], status: str = "active") -> str:
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(required, check_runs, status))
        return errors.getvalue()

    def _read_statuses(self) -> dict[str, str]:
        return map_statuses_by_fingerprint(self.root / "state", FIXED_NOW)

    def test_should_write_the_failure_of_an_optional_check_at_each_tick_and_signal_it_once(self):
        # Arrange
        self._tick(["build"], [FAILED_PREVIEW_OF_OAK])

        # Act
        errors = self._tick(["build"], [FAILED_PREVIEW_OF_OAK])

        # Assert
        self.assertEqual(errors, "brigade tick: oak: the optional check preview concluded failure on main\n")
        self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": "new"})

    def test_should_dismiss_the_signal_of_an_optional_check_once_it_succeeds_on_another_commit(self):
        # Arrange
        self._tick(["build"], [FAILED_PREVIEW_OF_OAK])

        # Act
        errors = self._tick(["build"], [PASSED_PREVIEW_OF_OAK])

        # Assert
        self.assertEqual(errors, "")
        self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": "dismissed"})

    def test_should_warn_at_each_tick_that_every_check_run_counts_where_the_main_branch_requires_none(self):
        # Arrange
        no_required_check: list[str] = []
        no_check_run: list[dict] = []
        self._tick(no_required_check, no_check_run)

        # Act
        errors = self._tick(no_required_check, no_check_run)

        # Assert
        self.assertEqual(
            errors,
            "brigade tick: oak: main requires no check on the forge, so every check run counts; set the required"
            " checks of main on the forge, or COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false on @PROJECT.oak\n",
        )

    def test_should_say_nothing_of_the_checks_of_a_paused_project(self):
        # Arrange
        no_required_check: list[str] = []

        # Act
        errors = self._tick(no_required_check, [FAILED_PREVIEW_OF_OAK], status="paused")

        # Assert
        self.assertEqual(errors, "")

    def test_should_neither_write_nor_signal_the_failure_of_an_optional_check_while_the_following_is_on_hold(self):
        # Arrange
        write_ledger(self.root, [FOLLOWING_OF_OAK_FAILED] * 3)

        # Act
        errors = self._tick(["build"], [FAILED_PREVIEW_OF_OAK])

        # Assert
        self.assertEqual(errors, "")
        self.assertEqual(self._read_statuses(), {})

    def test_should_name_on_a_dry_run_the_following_of_the_check_runs_on_hold(self):
        # Arrange
        write_ledger(self.root, [FOLLOWING_OF_OAK_FAILED] * 3)
        runtime = self._create_runtime(["build"], [FAILED_PREVIEW_OF_OAK])

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            document["actions_on_hold"],
            [
                {
                    "acted": "follow check runs on project oak",
                    "failures": 3,
                    "error": "gh: HTTP 502",
                    "next_retry": "2026-10-19T09:50:00Z",
                    "retry_requested": False,
                }
            ],
        )


PR_THREADS = BuiltInCollector(
    name="pr-threads", source="built-in", command="brigade.collectors.pr_threads", module=pr_threads
)
OPEN_PULL_REQUEST_BY_REPOSITORY = {"oak": 4, "elm": 7}
THREAD_BY_PULL_REQUEST = {
    4: {"id": "PRRT_oak4", "file": "src/cart.py", "line": 12, "author": "delairec", "body": "Name the total"},
    7: {"id": "PRRT_elm7", "file": "src/tree.py", "line": 3, "author": "delairec", "body": "Test the empty tree"},
}


def _refuse_the_listing(request: dict) -> dict:
    raise BrigadeError("gh: HTTP 502")


def _list_the_open_pull_request(request: dict) -> dict:
    return {
        "schema_version": 1,
        "pull_requests": [{"number": OPEN_PULL_REQUEST_BY_REPOSITORY[Path(request["repository"]).name]}],
    }


def create_connector_forge(list_pull_requests_of_elm) -> ForgeDouble:
    return ForgeDouble(
        {
            "list_pull_requests": lambda request: (
                list_pull_requests_of_elm(request)
                if Path(request["repository"]).name == "elm"
                else _list_the_open_pull_request(request)
            ),
            "list_check_runs": lambda request: {"schema_version": 1, "check_runs": []},
            "list_review_threads": lambda request: {
                "schema_version": 1,
                "threads": [THREAD_BY_PULL_REQUEST[request["number"]]],
            },
        }
    )


NINE = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)


class ConnectorTickTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "oak" / WAVE_HEAD).mkdir(parents=True)
        (self.root / "cache" / "refs" / "elm" / WAVE_HEAD).mkdir(parents=True)

    def _create_runtime(self, projects: dict, forge: ForgeDouble, now: datetime = NINE) -> Runtime:
        paths = create_test_paths(self.root)
        resolve_plugin = create_plugin_resolution(TURN_COUNTING_PROBE, forge)
        collectors = {
            "pr-threads": PR_THREADS,
            "check-runs": resolve_collector("check-runs", locate_collectors(self.root, paths)),
        }
        return create_test_runtime(
            paths,
            run_process=create_machine_double({"PROJECT": projects, "STUDY": PAUSED_BUILT_IN_STUDIES}, MACHINE_OUTPUTS),
            resolve_plugin=lambda kind, name, **options: (
                collectors[name] if kind == "collector" else resolve_plugin(kind, name, **options)
            ),
            now=now,
        )

    def _describe_project(self, name: str) -> tuple:
        return (("PATH", str(self.root / name)), ("MAIN", "main"), ("FORGE", "github"), ("STATUS", "active"))

    def _read_state_file(self, *parts: str) -> str:
        return self.root.joinpath("state", *parts).read_text(encoding="utf-8")


class TickRunningTheConnectorsTest(ConnectorTickTestCase):
    def test_should_record_the_review_threads_of_every_active_project_at_each_tick(self):
        # Arrange
        projects = {"elm": self._describe_project("elm"), "oak": self._describe_project("oak")}
        runtime = self._create_runtime(projects, create_connector_forge(_list_the_open_pull_request))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_state_file("inbox", "signals.jsonl"),
            '{"schema_version": 1, "ts": "2026-10-19T09:00:00Z", "event": "recorded", "kind": "review_thread",'
            ' "project": "elm", "fingerprint": "rt:PRRT_elm7", "evidence": {"pull_request": 7, "path": "src/tree.py",'
            ' "line": 3, "author": "delairec", "comment": "Test the empty tree"}}\n'
            '{"schema_version": 1, "ts": "2026-10-19T09:00:00Z", "event": "recorded", "kind": "review_thread",'
            ' "project": "oak", "fingerprint": "rt:PRRT_oak4", "evidence": {"pull_request": 4, "path": "src/cart.py",'
            ' "line": 12, "author": "delairec", "comment": "Name the total"}}\n',
        )

    def test_should_record_the_forge_error_of_the_connector_in_the_outcome_of_the_tick_for_the_project(self):
        # Arrange
        projects = {"elm": self._describe_project("elm")}
        runtime = self._create_runtime(projects, create_connector_forge(_refuse_the_listing))

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_state_file("ledger", "2026-10.jsonl"),
            '{"schema_version": 1, "ts": "2026-10-19T09:00:00Z", "event": "tick.action_failed",'
            ' "action": "CollectReviewThreads", "project": "elm", "wave": null, "task": null,'
            ' "milestone": null, "branch": null, "order": null, "study": null, "worktree": null, "run": null, "segment": null,'
            ' "error": "collector pr-threads exited 1\\ngh: HTTP 502"}\n',
        )
        self.assertEqual(document["actions_failed"], 1)

    def test_should_count_the_connector_actions_among_the_actions_applied(self):
        # Arrange
        projects = {"elm": self._describe_project("elm"), "oak": self._describe_project("oak")}
        runtime = self._create_runtime(projects, create_connector_forge(_list_the_open_pull_request))

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["actions_applied"], 4)

    def test_should_decide_the_connector_actions_on_a_dry_run_and_apply_none(self):
        # Arrange
        projects = {"elm": self._describe_project("elm"), "oak": self._describe_project("oak")}
        runtime = self._create_runtime(projects, create_connector_forge(_list_the_open_pull_request))

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {"action": "CollectCheckRuns", "project": "elm"},
                {"action": "CollectReviewThreads", "project": "elm"},
                {"action": "CollectCheckRuns", "project": "oak"},
                {"action": "CollectReviewThreads", "project": "oak"},
            ],
        )
        self.assertFalse(self.root.joinpath("state", "inbox", "signals.jsonl").exists())

    def test_should_record_the_review_threads_of_the_other_projects_when_the_forge_fails_for_one(self):
        # Arrange
        projects = {"elm": self._describe_project("elm"), "oak": self._describe_project("oak")}
        runtime = self._create_runtime(projects, create_connector_forge(_refuse_the_listing))

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_state_file("inbox", "signals.jsonl"),
            '{"schema_version": 1, "ts": "2026-10-19T09:00:00Z", "event": "recorded", "kind": "review_thread",'
            ' "project": "oak", "fingerprint": "rt:PRRT_oak4", "evidence": {"pull_request": 4, "path": "src/cart.py",'
            ' "line": 12, "author": "delairec", "comment": "Name the total"}}\n',
        )


COLLECTION_OF_ELM = {
    "action": "CollectReviewThreads",
    "project": "elm",
    "wave": None,
    "task": None,
    "milestone": None,
    "branch": None,
    "order": None,
    "study": None,
    "worktree": None,
    "run": None,
    "segment": None,
}
COLLECTION_FAILED = {
    "schema_version": 1,
    "event": "tick.action_failed",
    **COLLECTION_OF_ELM,
    "error": "collector pr-threads exited 1\ngh: HTTP 502",
}
COLLECTION_FAILED_AT_EIGHT = {**COLLECTION_FAILED, "ts": "2026-10-19T08:00:00Z"}
COLLECTION_FAILED_AT_TEN_TO_NINE = {**COLLECTION_FAILED, "ts": "2026-10-19T08:50:00Z"}
COLLECTION_FAILED_AT_TEN = {**COLLECTION_FAILED, "ts": "2026-10-19T10:00:00Z"}
RETRY_REQUESTED = {
    "schema_version": 1,
    "ts": "2026-10-19T08:55:00Z",
    "event": "tick.action_retry_requested",
    **COLLECTION_OF_ELM,
}
ON_HOLD_SINCE_TEN_TO_NINE = [COLLECTION_FAILED_AT_TEN_TO_NINE] * 3
LAUNCH_NO_WAVE_HOLDS_FAILED = {
    **COLLECTION_FAILED_AT_TEN_TO_NINE,
    "action": "LaunchTask",
    "wave": "elm_w1",
    "task": "T1",
}
ONCE = Namespace(log_file=None, mode="once")


class TickHoldingAnActionThatFailedThreeTimesTest(ConnectorTickTestCase):
    def setUp(self):
        super().setUp()
        self.projects = {"elm": self._describe_project("elm")}
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def _create_failing_runtime(self, now: datetime = NINE) -> Runtime:
        return self._create_runtime(self.projects, create_connector_forge(_refuse_the_listing), now)

    def _create_passing_runtime(self) -> Runtime:
        return self._create_runtime(self.projects, create_connector_forge(_list_the_open_pull_request))

    def test_should_apply_the_action_or_hold_it_by_the_course_of_its_failures(self):
        # Arrange
        rows = [
            ("failed twice", [COLLECTION_FAILED_AT_TEN_TO_NINE] * 2, 1),
            ("failed three times within the hour", ON_HOLD_SINCE_TEN_TO_NINE, 0),
            ("failed last an hour before", [COLLECTION_FAILED_AT_EIGHT] * 3, 1),
            ("asked to be tried again", [*ON_HOLD_SINCE_TEN_TO_NINE, RETRY_REQUESTED], 1),
            ("failed last after this tick", [COLLECTION_FAILED_AT_TEN] * 3, 1),
        ]
        for case, events, expected in rows:
            with self.subTest(case):
                # Arrange
                create_test_paths(self.root).sleep_record_file.unlink(missing_ok=True)
                write_ledger(self.root, events)

                # Act
                document = COMMAND.run(ONCE, self._create_failing_runtime())

                # Assert
                self.assertEqual(document["actions_failed"], expected)
                self.assertEqual(document["actions_applied"], 1)

    def test_should_tell_the_hold_in_the_inbox_and_dismiss_it_once_the_action_passes(self):
        # Arrange
        write_ledger(self.root, [COLLECTION_FAILED_AT_EIGHT] * 2)
        COMMAND.run(ONCE, self._create_failing_runtime())
        held = list_signal_statuses(self.root / "state", NINE)
        append_event(create_test_paths(self.root), NINE, TickActionRetryRequested.from_document(RETRY_REQUESTED))

        # Act
        COMMAND.run(ONCE, self._create_passing_runtime())

        # Assert
        self.assertEqual(held, ["action_on_hold new"])
        self.assertEqual(
            list_signal_statuses(self.root / "state", NINE), ["action_on_hold dismissed", "review_thread new"]
        )

    def test_should_record_the_action_planned_no_more_of_a_project_it_read(self):
        # Arrange
        write_ledger(self.root, [LAUNCH_NO_WAVE_HOLDS_FAILED])

        # Act
        COMMAND.run(ONCE, self._create_passing_runtime())

        # Assert
        self.assertEqual(
            list_recorded_actions(self.root / "state"),
            ["tick.action_failed LaunchTask", "tick.action_unplanned LaunchTask"],
        )

    def test_should_name_on_a_dry_run_the_action_on_hold_in_place_of_deciding_it(self):
        # Arrange
        check_runs = {"action": "CollectCheckRuns", "project": "elm"}
        review_threads = {"action": "CollectReviewThreads", "project": "elm"}
        held = {
            "acted": "collect review threads on project elm",
            "failures": 3,
            "error": "collector pr-threads exited 1\ngh: HTTP 502",
            "next_retry": "2026-10-19T09:50:00Z",
            "retry_requested": False,
        }
        rows = [
            ("held back", ON_HOLD_SINCE_TEN_TO_NINE + [LAUNCH_NO_WAVE_HOLDS_FAILED] * 3, [check_runs], [held]),
            (
                "asked to be tried again",
                [*ON_HOLD_SINCE_TEN_TO_NINE, RETRY_REQUESTED],
                [check_runs, review_threads],
                [{**held, "retry_requested": True}],
            ),
            ("not on hold", ON_HOLD_SINCE_TEN_TO_NINE[:2], [check_runs, review_threads], []),
        ]
        for case, events, decided, on_hold in rows:
            with self.subTest(case):
                # Arrange
                write_ledger(self.root, events)

                # Act
                document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self._create_passing_runtime())

                # Assert
                self.assertEqual(document["decisions"], decided)
                self.assertEqual(document["actions_on_hold"], on_hold)

    def test_should_fall_asleep_with_the_action_on_hold_and_wake_at_its_next_retry(self):
        # Arrange
        write_ledger(self.root, [COLLECTION_FAILED_AT_EIGHT] * 2)
        sleep_record_file = create_test_paths(self.root).sleep_record_file
        for minute in (50, 55, 58, 59):
            COMMAND.run(ONCE, self._create_failing_runtime(datetime(2026, 10, 19, 8, minute, tzinfo=UTC)))
        fallen = read_sleep_record(sleep_record_file)
        modes = []

        # Act
        for minute in (45, 50, 55):
            now = datetime(2026, 10, 19, 9, minute, tzinfo=UTC)
            modes.append(COMMAND.run(ONCE, self._create_failing_runtime(now))["mode"])

        # Assert
        self.assertEqual(
            fallen.sleep.awaits,
            (
                Awaited(
                    act=(
                        "the retry to collect review threads on project elm at 2026-10-19T09:50:00Z,"
                        " on hold after 3 failures"
                    ),
                    project="elm",
                ),
            ),
        )
        self.assertEqual(modes, ["watch", "once", "watch"])

    def test_should_stay_awake_at_each_of_the_first_three_failures(self):
        # Arrange
        sleep_record_file = create_test_paths(self.root).sleep_record_file
        ticks_at_rest = []

        # Act
        for minute in (0, 5, 10, 15):
            COMMAND.run(ONCE, self._create_failing_runtime(datetime(2026, 10, 19, 9, minute, tzinfo=UTC)))
            ticks_at_rest.append(read_sleep_record(sleep_record_file).ticks_at_rest)

        # Assert
        self.assertEqual(ticks_at_rest, [0, 0, 0, 1])


MILESTONE_BRANCH = "integration/tides"
WAVE_CLOSED = {
    "schema_version": 1,
    "ts": "2026-10-18T13:00:00Z",
    "event": "wave.closed",
    "wave": "tidepool_w16",
    "pr": 206,
}
MILESTONE_PR_OPENED = {
    "schema_version": 1,
    "ts": "2026-10-18T13:30:00Z",
    "event": "milestone.pr_opened",
    "project": "tidepool",
    "milestone": "M4",
    "pr": 77,
    "login": "tidepool-cli",
}
MILESTONE_M4_REPORTED = {
    "schema_version": 1,
    "ts": "2026-10-19T09:00:00Z",
    "event": "milestone.reported",
    "project": "tidepool",
    "milestone": "M4",
    "run": ANY,
    "login": "tidepool-cli",
}
MILESTONE_PULL_REQUEST_MERGED = {**INTEGRATION_PULL_REQUEST_OPEN_INTO_MAIN, "number": 77, "state": "merged"}
TASK_OF_M4_TO_DELIVER = (("TITLE", "Tide table"), ("TYPE", "feat"), ("MILESTONE", "@MILESTONE.M4"), ("STATUS", "todo"))
TASK_OF_M4_DRAFTED = (("TITLE", "Tide table"), ("TYPE", "feat"), ("MILESTONE", "@MILESTONE.M4"), ("STATUS", "draft"))
TASK_OF_M5_DELIVERED = (
    ("TITLE", "Tide table"),
    ("TYPE", "feat"),
    ("MILESTONE", "@MILESTONE.M5"),
    ("STATUS", "implemented"),
    ("DELIVERED_BY", "42"),
)
WAVE_OF_ANOTHER_PROJECT_STARTED = {
    **WAVE_STARTED,
    "wave": "reef_w3",
    "project": "reef",
    "branch": "integration/reef_w3",
}
WAVE_OF_ANOTHER_PROJECT_CLOSED = {**WAVE_CLOSED, "wave": "reef_w3", "pr": 12}
OPEN_WAVE_OF_M4_STARTED = {
    **WAVE_STARTED,
    "ts": "2026-10-18T14:00:00Z",
    "wave": "tidepool_w17",
    "branch": "integration/tidepool_w17",
    "tasks": ["T8"],
}
OPEN_WAVE_OF_M5_STARTED = {**OPEN_WAVE_OF_M4_STARTED, "tasks": ["T9"]}
OPEN_WAVE_OF_ANOTHER_PROJECT_STARTED = {**WAVE_OF_ANOTHER_PROJECT_STARTED, "ts": "2026-10-18T14:00:00Z"}
NO_REQUEST: dict = {}
NO_OTHER_PROJECT = {}
MILESTONE_BRANCH_DELETED_FROM_THE_FORGE = CommandFailed(
    ("git", "fetch", "--quiet", "origin", MILESTONE_BRANCH), 128, "couldn't find remote ref integration/tides"
)
LS_REMOTE_OF_THE_MILESTONE_BRANCH = (
    "git",
    "ls-remote",
    "--quiet",
    "--exit-code",
    "--heads",
    "origin",
    f"refs/heads/{MILESTONE_BRANCH}",
)
MILESTONE_BRANCH_OFF_THE_FORGE = ProcessAnswer(exit_code=2)


class TickReportingAMilestoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.forge = OpeningForgeDouble(NO_PULL_REQUEST_FROM_ANY_BRANCH)
        self.spawn = SpawnRecorderDouble()
        write_ledger(
            self.root,
            [WAVE_STARTED, _record_task_state("merged"), CUT_OF_M4, WAVE_REPORTED, WAVE_PR_OPENED, WAVE_CLOSED],
        )

    def _create_runtime(
        self,
        forge: OpeningForgeDouble,
        tasks: dict,
        answers: dict = MACHINE_ANSWERS,
        projects: dict = NO_OTHER_PROJECT,
        requests: dict = NO_REQUEST,
        forge_name: str = "github",
    ) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {
                "tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", forge_name)),
                **projects,
            },
            "TASK": tasks,
            "MILESTONE": {"M4": MILESTONE_M4, "M5": (("STATUS", "active"), ("TITLE", "Currents"))},
            "REQUEST": requests,
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=ScriptedProcessRunner(
                {**answers, ("git", "ls-remote"): ProcessAnswer(stdout="")}, fallback=create_corpus_double(corpus)
            ).run,
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def _read_reported_milestones(self) -> list[dict]:
        return select_reported_milestones(self._read_milestone_events())

    def _read_milestone_events(self) -> list[dict]:
        return select_milestone_events(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_report_the_milestone_once_its_last_wave_is_closed(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        self.assertEqual(self._read_reported_milestones(), [MILESTONE_M4_REPORTED])

    def test_should_record_the_report_with_the_run_it_detaches_and_the_login_of_the_cli(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        [[*_, reported_run]] = self.spawn.argvs
        self.assertEqual(self.spawn.argvs, [("order", "run", "milestone-report", "--run-id", reported_run)])
        self.assertEqual(
            self._read_milestone_events(),
            [
                CUT_OF_M4,
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "milestone.reported",
                    "project": "tidepool",
                    "milestone": "M4",
                    "run": reported_run,
                    "login": "tidepool-cli",
                },
            ],
        )

    def test_should_hand_the_report_run_the_branch_the_waves_and_the_tasks_of_the_milestone(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        [[*_, reported_run]] = self.spawn.argvs
        record = json.loads((self.root / "state" / "runs" / reported_run / "order.json").read_text(encoding="utf-8"))
        self.assertEqual(
            record["order"]["params"],
            [
                (
                    'milestone={"project": "tidepool", "milestone": "M4", "branch": "integration/tides",'
                    ' "waves": ["tidepool_w16"], "tasks": ["T7"], "reads_pull_requests": true}'
                )
            ],
        )

    def test_should_record_the_report_of_a_project_without_a_forge_with_no_login(self):
        # Arrange
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED}, forge_name="none")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_reported_milestones(), [{**MILESTONE_M4_REPORTED, "login": None}])

    def test_should_open_no_pull_request_of_the_milestone_before_its_report(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        self.assertEqual(self.forge.opened, [])

    def test_should_report_it_once_whatever_the_ticks_after_it(self):
        # Arrange
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED})
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_reported_milestones(), [MILESTONE_M4_REPORTED])

    def test_should_report_it_beside_the_pull_request_opened_for_another_milestone(self):
        for case, opened_elsewhere in [
            ("another milestone of the project", {**MILESTONE_PR_OPENED, "milestone": "M5"}),
            ("the milestone of the same name of another project", {**MILESTONE_PR_OPENED, "project": "reef"}),
        ]:
            with self.subTest(case=case):
                # Arrange
                write_ledger(
                    self.root,
                    [
                        WAVE_STARTED,
                        _record_task_state("merged"),
                        CUT_OF_M4,
                        WAVE_REPORTED,
                        WAVE_PR_OPENED,
                        WAVE_CLOSED,
                        opened_elsewhere,
                    ],
                )
                forge = OpeningForgeDouble(NO_PULL_REQUEST_FROM_ANY_BRANCH)

                # Act
                COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge, {"T7": TASK_DELIVERED}))

                # Assert
                self.assertEqual(self._read_reported_milestones(), [MILESTONE_M4_REPORTED])

    def test_should_report_it_beside_the_report_of_another_milestone(self):
        for case, reported_elsewhere in [
            ("another milestone of the project", {**MILESTONE_M4_REPORTED, "milestone": "M5", "run": "r1"}),
            (
                "the milestone of the same name of another project",
                {**MILESTONE_M4_REPORTED, "project": "reef", "run": "r1"},
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                write_ledger(
                    self.root,
                    [
                        WAVE_STARTED,
                        _record_task_state("merged"),
                        CUT_OF_M4,
                        WAVE_REPORTED,
                        WAVE_PR_OPENED,
                        WAVE_CLOSED,
                        reported_elsewhere,
                    ],
                )

                # Act
                COMMAND.run(
                    Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED})
                )

                # Assert
                self.assertEqual(self._read_reported_milestones(), [reported_elsewhere, MILESTONE_M4_REPORTED])

    def test_should_report_none_on_the_closed_wave_of_another_project(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, WAVE_OF_ANOTHER_PROJECT_STARTED, WAVE_OF_ANOTHER_PROJECT_CLOSED])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        self.assertEqual(self._read_reported_milestones(), [])

    def test_should_report_it_beside_an_open_wave_of_no_task_of_the_milestone(self):
        for case, open_wave, tasks, projects in [
            (
                "another milestone of the project",
                OPEN_WAVE_OF_M5_STARTED,
                {"T9": TASK_OF_M5_DELIVERED},
                NO_OTHER_PROJECT,
            ),
            (
                "a task of the same name in another project",
                OPEN_WAVE_OF_ANOTHER_PROJECT_STARTED,
                {},
                {"reef": (("PATH", str(self.root / "reef")), ("MAIN", "main"), ("FORGE", "github"))},
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                (self.root / "cache" / "refs" / "reef" / WAVE_HEAD).mkdir(parents=True, exist_ok=True)
                write_ledger(
                    self.root,
                    [
                        WAVE_STARTED,
                        _record_task_state("merged"),
                        CUT_OF_M4,
                        WAVE_REPORTED,
                        WAVE_PR_OPENED,
                        WAVE_CLOSED,
                        open_wave,
                    ],
                )
                answers = {
                    **MACHINE_ANSWERS,
                    (
                        "git",
                        "ls-remote",
                        "--quiet",
                        "--exit-code",
                        "--heads",
                        "origin",
                        f"refs/heads/{open_wave['branch']}",
                    ): (ProcessAnswer(exit_code=2)),
                    ("git", "push", "--quiet", "origin", open_wave["branch"]): ProcessAnswer(),
                }
                forge = OpeningForgeDouble(NO_PULL_REQUEST_FROM_ANY_BRANCH)
                runtime = self._create_runtime(forge, {"T7": TASK_DELIVERED, **tasks}, answers, projects)

                # Act
                with contextlib.redirect_stderr(io.StringIO()):
                    COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

                # Assert
                self.assertEqual(self._read_reported_milestones(), [MILESTONE_M4_REPORTED])

    def test_should_skip_a_milestone_whose_branch_cannot_be_fetched(self):
        # Arrange
        answers = {
            **MACHINE_ANSWERS,
            ("git", "fetch", "--quiet", "origin", MILESTONE_BRANCH): MILESTONE_BRANCH_DELETED_FROM_THE_FORGE,
            LS_REMOTE_OF_THE_MILESTONE_BRANCH: MILESTONE_BRANCH_OFF_THE_FORGE,
        }
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED}, answers)
        reported = io.StringIO()

        # Act
        with contextlib.redirect_stderr(reported):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            f"brigade tick: the milestone M4 of tidepool skipped: {MILESTONE_BRANCH_DELETED_FROM_THE_FORGE}",
            reported.getvalue().splitlines(),
        )

    def test_should_leave_as_it_is_an_action_on_hold_of_a_project_it_read_in_part(self):
        # Arrange
        failed = {**COLLECTION_FAILED_AT_TEN_TO_NINE, "project": "tidepool", "action": "RebaseMilestone"}
        write_ledger(self.root, [CUT_OF_M4, *[{**failed, "milestone": "M4", "branch": MILESTONE_BRANCH}] * 3])
        answers = {
            **MACHINE_ANSWERS,
            ("git", "fetch", "--quiet", "origin", MILESTONE_BRANCH): MILESTONE_BRANCH_DELETED_FROM_THE_FORGE,
            LS_REMOTE_OF_THE_MILESTONE_BRANCH: MILESTONE_BRANCH_OFF_THE_FORGE,
        }
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED}, answers)

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(ONCE, runtime)
            document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertNotIn("tick.action_unplanned RebaseMilestone", list_recorded_actions(self.root / "state"))
        (held,) = document["actions_on_hold"]
        self.assertEqual(held["failures"], 3)

    def test_should_report_it_beside_the_milestone_of_a_project_no_longer_registered(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_REPORTED,
                WAVE_PR_OPENED,
                WAVE_CLOSED,
                {**CUT_OF_M4, "project": "reef"},
            ],
        )

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(self.forge, {"T7": TASK_DELIVERED}))

        # Assert
        self.assertEqual(self._read_reported_milestones(), [MILESTONE_M4_REPORTED])

    def test_should_report_none_while_a_task_of_the_milestone_is_todo_at_its_branch(self):
        # Arrange
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED, "T8": TASK_OF_M4_TO_DELIVER})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_reported_milestones(), [])

    def test_should_report_none_while_a_task_of_the_milestone_is_draft_at_its_branch(self):
        # Arrange
        runtime = self._create_runtime(self.forge, {"T7": TASK_DELIVERED, "T8": TASK_OF_M4_DRAFTED})

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_reported_milestones(), [])

    def test_should_name_the_open_tasks_holding_the_pull_request_of_the_milestone_in_the_dry_run(self):
        # Arrange
        runtime = self._create_runtime(
            self.forge, {"T7": TASK_DELIVERED, "T8": TASK_OF_M4_DRAFTED, "T9": TASK_OF_M4_TO_DELIVER}
        )

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(document["snapshot"]["milestones"][0]["open_tasks"], ["T8", "T9"])

    def test_should_report_none_while_no_closed_wave_holds_a_task_of_the_milestone(self):
        # Arrange
        runtime = self._create_runtime(self.forge, {"T7": TASK_OF_M5_DELIVERED})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_reported_milestones(), [])

    def test_should_record_the_close_of_the_milestone_once_its_pull_request_is_merged(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_REPORTED,
                WAVE_PR_OPENED,
                WAVE_CLOSED,
                MILESTONE_PR_OPENED,
            ],
        )
        forge = OpeningForgeDouble({MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_MERGED})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge, {"T7": TASK_DELIVERED}))

        # Assert
        self.assertEqual(
            self._read_milestone_events(),
            [
                CUT_OF_M4,
                MILESTONE_PR_OPENED,
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "milestone.closed",
                    "project": "tidepool",
                    "milestone": "M4",
                    "pr": 77,
                },
            ],
        )

    def test_should_deliver_the_pattern_whose_request_the_closed_milestone_delivers(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_REPORTED,
                WAVE_PR_OPENED,
                WAVE_CLOSED,
                MILESTONE_PR_OPENED,
            ],
        )
        (self.root / "config" / "patterns.awawa").write_text(
            'PATTERN CartTimeouts\n\tTITLE "the cart tests fail on a timeout"\n\tSTATUS ratified\n\tACTION wave\n',
            encoding="utf-8",
        )
        request_from_the_pattern = {
            "tidepool_r1": (("PROJECT", "@PROJECT.tidepool"), ("MILESTONE", "M4"), ("FROM", "@PATTERN.CartTimeouts"))
        }
        forge = OpeningForgeDouble({MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_MERGED})

        # Act
        COMMAND.run(
            Namespace(log_file=None, mode="once"),
            self._create_runtime(forge, {"T7": TASK_DELIVERED}, requests=request_from_the_pattern),
        )

        # Assert
        self.assertEqual(
            (self.root / "config" / "patterns.awawa").read_text(encoding="utf-8"),
            'PATTERN CartTimeouts\n\tTITLE "the cart tests fail on a timeout"\n\tSTATUS delivered\n\tACTION wave\n',
        )

    def test_should_record_the_close_once_whatever_the_ticks_after_it(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_REPORTED,
                WAVE_PR_OPENED,
                WAVE_CLOSED,
                MILESTONE_PR_OPENED,
            ],
        )
        runtime = self._create_runtime(
            OpeningForgeDouble({MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_MERGED}), {"T7": TASK_DELIVERED}
        )
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_milestone_events(),
            [
                CUT_OF_M4,
                MILESTONE_PR_OPENED,
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "milestone.closed",
                    "project": "tidepool",
                    "milestone": "M4",
                    "pr": 77,
                },
            ],
        )

    def test_should_record_the_close_of_a_milestone_whose_branch_the_forge_deleted_at_the_merge(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_REPORTED,
                WAVE_PR_OPENED,
                WAVE_CLOSED,
                MILESTONE_PR_OPENED,
            ],
        )
        answers = {
            **MACHINE_ANSWERS,
            ("git", "fetch", "--quiet", "origin", MILESTONE_BRANCH): MILESTONE_BRANCH_DELETED_FROM_THE_FORGE,
            LS_REMOTE_OF_THE_MILESTONE_BRANCH: MILESTONE_BRANCH_OFF_THE_FORGE,
        }
        runtime = self._create_runtime(
            OpeningForgeDouble({MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_MERGED}), {"T7": TASK_DELIVERED}, answers
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "milestone.closed",
                "project": "tidepool",
                "milestone": "M4",
                "pr": 77,
            },
            self._read_milestone_events(),
        )


SHA_OF_THE_PULL_REQUEST_HEAD = "a3e4d5f"
TASK_DELIVERED_TO_ITS_FIRST_WORDING = (*TASK_DELIVERED, ("SPEC", "the tide table lists the low tides"))
TASK_AMENDED_ON_THE_WAVE_BRANCH = (*TASK_TO_DELIVER, ("SPEC", "the tide table lists the low and the high tides"))
OUTPUTS_OF_AN_AMENDED_TASK = {
    **MACHINE_ANSWERS,
    ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "8885daa^{commit}"): ProcessAnswer(
        stdout=f"{SHA_OF_THE_PULL_REQUEST_HEAD}\n"
    ),
}


class TickRebuildingATaskAmendedOnItsWaveBranchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.pull_request_tree = self.root / "cache" / "refs" / "tidepool" / SHA_OF_THE_PULL_REQUEST_HEAD
        self.pull_request_tree.mkdir(parents=True)
        self.repository = self.root / "tidepool"
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.worktree.mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_AMENDED_ON_THE_WAVE_BRANCH},
        }
        on_the_pull_request = {**corpus, "TASK": {"T7": TASK_DELIVERED_TO_ITS_FIRST_WORDING}}
        self.machine = ScriptedProcessRunner(
            OUTPUTS_OF_AN_AMENDED_TASK,
            fallback=lambda request: answer_from_corpus(
                on_the_pull_request if request.argv[-1] == str(self.pull_request_tree) else corpus, request
            ),
        )
        write_ledger(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=self.machine.run,
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, RebasingForgeDouble([BEHIND_PULL_REQUEST])), self.root
            ),
        )

    def test_should_launch_the_rebuild_on_the_fallback_while_the_client_is_on_a_rate_limit(self):
        # Arrange
        serve_from_the_fallback(self.root, LEDGER_OF_A_TASK_IN_VERIFYING)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T7-rebuild.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                    "--fallback",
                )
            ],
        )

    def test_should_launch_the_build_slot_on_the_worktree_of_the_task_and_rebase_nothing(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(select_argvs_opening_on(self.machine.argvs, GIT_REBASE, GIT_PUSH), [])
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "build-task",
                    "task=@TASK.T7",
                    "base=integration/M4",
                    "--slot",
                    "build",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--brief",
                    str(self.root / "state" / "briefs" / "tidepool_w16-T7-rebuild.md"),
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )

    def test_should_record_the_task_in_fixing_for_the_amendment_of_its_entity(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            json.loads((self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()[5]),
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "task.state",
                "wave": "tidepool_w16",
                "task": "T7",
                "state": "fixing",
                "reason": "the entity of the task amended on integration/M4",
            },
        )

    def test_should_print_the_rebuild_with_its_task_its_pull_request_and_its_base_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {
                    "action": "RebuildTask",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "base": "integration/M4",
                    "task": "T7",
                    "task_branch": "feature/T7-tide-table",
                    "pr": 42,
                    "worktree": str(self.worktree),
                    "reason": "the entity of the task amended on integration/M4",
                    "amendment": {
                        "on_pull_request": {
                            "name": "T7",
                            "fields": (
                                {"name": "TITLE", "value": "Tide table"},
                                {"name": "TYPE", "value": "feat"},
                                {"name": "MILESTONE", "value": "@MILESTONE.M4"},
                                {"name": "STATUS", "value": "implemented"},
                                {"name": "DELIVERED_BY", "value": "42"},
                                {"name": "SPEC", "value": "the tide table lists the low tides"},
                            ),
                        },
                        "on_wave": {
                            "name": "T7",
                            "fields": (
                                {"name": "TITLE", "value": "Tide table"},
                                {"name": "TYPE", "value": "feat"},
                                {"name": "MILESTONE", "value": "@MILESTONE.M4"},
                                {"name": "STATUS", "value": "todo"},
                                {"name": "SPEC", "value": "the tide table lists the low and the high tides"},
                            ),
                        },
                    },
                    "on_fallback": False,
                },
                {"action": "CollectCheckRuns", "project": "tidepool"},
                {"action": "CollectReviewThreads", "project": "tidepool"},
            ],
        )


WAVE_OF_TWO_TASKS_STARTED = {**WAVE_STARTED, "tasks": ["T7", "T8"]}


class TickBoundingItsReadsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        (self.repository / ".brigade" / "worktrees" / "T7").mkdir(parents=True)
        (self.repository / ".brigade" / "worktrees" / "T8").mkdir(parents=True)
        corpus = {
            "STUDY": {"triage": PAUSED_TRIAGE},
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_TO_DELIVER, "T8": TASK_TO_DELIVER},
        }
        self.processes = ScriptedProcessRunner(MACHINE_ANSWERS, fallback=create_corpus_double(corpus))
        self.readings = LedgerReaderDouble()
        write_ledger(self.root, [WAVE_OF_TWO_TASKS_STARTED])

    def _create_runtime(self) -> Runtime:
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=self.processes.run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)),
                self.root,
            ),
            read_ledger=self.readings.read,
        )

    def test_should_read_the_ledger_once_over_the_rounds_of_a_tick(self):
        # Arrange
        runtime = self._create_runtime()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self.readings.state_roots, [self.root / "state"])

    def test_should_read_the_references_of_each_task_once_over_the_rounds_of_a_tick(self):
        # Arrange
        runtime = self._create_runtime()

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        wave_tree = str(self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD)
        self.assertEqual(
            select_argvs_opening_on(self.processes.argvs, ("awawa", "refs")),
            [
                ("awawa", "refs", "@TASK.T7", "--json", wave_tree),
                ("awawa", "refs", "@TASK.T8", "--json", wave_tree),
            ],
        )


HEAD_OF_THE_WAVE_AFTER_THE_MERGE = "a1b2c3d"


class WaveBranchMovedByTheMergeDouble:
    def __init__(self, forge: MergingForgeDouble, processes: ScriptedProcessRunner):
        self.forge = forge
        self.processes = processes
        self.moved = ScriptedProcessRunner(
            {("git", "rev-parse", "--verify"): ProcessAnswer(stdout=f"{HEAD_OF_THE_WAVE_AFTER_THE_MERGE}\n")}
        )

    def run(self, request):
        if self.forge.merges and request.argv[:3] == ("git", "rev-parse", "--verify"):
            return self.moved.run(request)
        return self.processes.run(request)


class TickReadingTheReferencesOfAWaveItMovedTest(unittest.TestCase):
    def test_should_read_the_references_of_each_task_again_on_the_wave_branch_the_merge_moved(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(root)
        (root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        (root / "cache" / "refs" / "tidepool" / HEAD_OF_THE_WAVE_AFTER_THE_MERGE).mkdir(parents=True)
        repository = root / "tidepool"
        (repository / ".brigade" / "worktrees" / "T8").mkdir(parents=True)
        write_ledger(root, LEDGER_OF_A_VERIFIED_TASK)
        corpus = {
            "STUDY": {"triage": PAUSED_TRIAGE},
            "PROJECT": {"tidepool": (("PATH", str(repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_DELIVERED, "T8": TASK_AFTER_T7},
        }
        processes = ScriptedProcessRunner(MACHINE_ANSWERS, fallback=create_corpus_double(corpus))
        forge = MergingForgeDouble({"feature/T7-tide-table": GREEN_PULL_REQUEST})
        runtime = create_test_runtime(
            create_test_paths(root),
            run_process=WaveBranchMovedByTheMergeDouble(forge, processes).run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(create_plugin_resolution(TURN_COUNTING_PROBE, forge), root),
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        wave_tree = str(root / "cache" / "refs" / "tidepool" / WAVE_HEAD)
        moved_wave_tree = str(root / "cache" / "refs" / "tidepool" / HEAD_OF_THE_WAVE_AFTER_THE_MERGE)
        self.assertEqual(
            select_argvs_opening_on(processes.argvs, ("awawa", "refs")),
            [
                ("awawa", "refs", "@TASK.T7", "--json", wave_tree),
                ("awawa", "refs", "@TASK.T8", "--json", wave_tree),
                ("awawa", "refs", "@TASK.T7", "--json", moved_wave_tree),
                ("awawa", "refs", "@TASK.T8", "--json", moved_wave_tree),
            ],
        )


TASK_NAMING_NO_MILESTONE_PARKED = (("TITLE", "Tide table"), ("TYPE", "feat"), ("STATUS", "todo"))
WAVE_OF_NO_MILESTONE_STARTED = {
    "schema_version": 2,
    "ts": "2026-10-18T09:00:00Z",
    "event": "wave.started",
    "wave": "tidepool_w16",
    "project": "tidepool",
    "tasks": ["T7"],
}
PULL_REQUEST_OF_T7_INTO_MAIN = {**INTEGRATION_PULL_REQUEST_OPEN_INTO_MAIN, "number": 212}


class TickReportingATaskNamingNoMilestoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        (self.repository / ".brigade" / "worktrees" / "T7").mkdir(parents=True)
        self.forge = OpeningForgeDouble({"feature/T7-tide-table": PULL_REQUEST_OF_T7_INTO_MAIN})
        self.spawn = SpawnRecorderDouble()
        write_ledger(self.root, [WAVE_OF_NO_MILESTONE_STARTED, _record_task_state("parked")])

    def _create_runtime(self, forge_name: str = "github") -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", forge_name))},
            "TASK": {"T7": TASK_NAMING_NO_MILESTONE_PARKED},
            "MILESTONE": {},
            "REQUEST": NO_REQUEST,
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=ScriptedProcessRunner(
                {**MACHINE_ANSWERS, ("git", "ls-remote"): ProcessAnswer(stdout="")},
                fallback=create_corpus_double(corpus),
            ).run,
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, self.forge), self.root
            ),
        )

    def _read_reported_tasks(self) -> list[dict]:
        return select_reported_tasks(
            map(json.loads, (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines())
        )

    def test_should_record_the_report_of_a_parked_task_with_the_run_it_detaches_and_the_login_of_the_cli(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime())

        # Assert
        reported_run = self.spawn.argvs[0][-1]
        self.assertEqual(self.spawn.argvs[0], ("order", "run", "task-report", "--run-id", reported_run))
        self.assertEqual(
            self._read_reported_tasks(),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.reported",
                    "project": "tidepool",
                    "task": "T7",
                    "run": reported_run,
                    "login": "tidepool-cli",
                }
            ],
        )

    def test_should_record_the_report_of_a_project_without_a_forge_with_no_login(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge_name="none"))

        # Assert
        reported_run = self.spawn.argvs[0][-1]
        self.assertEqual(
            self._read_reported_tasks(),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.reported",
                    "project": "tidepool",
                    "task": "T7",
                    "run": reported_run,
                    "login": None,
                }
            ],
        )


CLOSE_OF_M4 = {
    "schema_version": 1,
    "ts": "2026-10-19T09:30:00Z",
    "event": "milestone.closed",
    "project": "tidepool",
    "milestone": "M4",
    "pr": 90,
}
DELETION_OF_THE_MILESTONE_BRANCH = ("git", "branch", "--quiet", "-D", "integration/tides")
MILESTONE_BRANCH_OUTSIDE_MAIN = ("git", "rev-list", WAVE_HEAD, "--not", "main")
MILESTONE_BRANCH_FOUND_IN_MAIN = ("git", "cherry", "main", WAVE_HEAD)


CUT_OF_M5 = {**CUT_OF_M4, "milestone": "M5", "branch": "integration/reefs"}
CLOSE_OF_M5 = {**CLOSE_OF_M4, "milestone": "M5", "pr": 92}
REEFS_HEAD = "a1b2c3d"
HEAD_OF_THE_REEFS_BRANCH = ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/reefs")
BRANCH_DELETION = ("git", "branch", "--quiet", "-D")


class IntegrationBranchDeletingRunnerDouble(ScriptedProcessRunner):
    def run(self, request):
        record = super().run(request)
        if request.argv[: len(BRANCH_DELETION)] == BRANCH_DELETION:
            self.answers[("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{request.argv[-1]}")] = ProcessAnswer(
                exit_code=1
            )
        return record


class TickRemovingTheBranchOfAClosedMilestoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.worktree = self.root / "tidepool" / ".brigade" / "worktrees" / "integration-tides"
        self.worktree.mkdir(parents=True)
        write_ledger(self.root, [CUT_OF_M4, CLOSE_OF_M4])
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"))},
            "TASK": {},
        }
        self.machine = IntegrationBranchDeletingRunnerDouble(
            {
                **MACHINE_ANSWERS,
                ("awawa", "status", "MILESTONE"): NO_ACTIVE_MILESTONE,
                ("git", "worktree", "remove"): ProcessAnswer(),
                DELETION_OF_THE_MILESTONE_BRANCH: ProcessAnswer(),
            },
            fallback=create_corpus_double(corpus),
        )
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=self.machine.run,
            resolve_plugin=create_plugin_resolution(
                TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
            ),
        )

    def test_should_remove_the_worktree_then_the_local_branch_of_the_closed_milestone(self):
        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            select_argvs_opening_on(self.machine.argvs, ("git", "worktree", "remove"), ("git", "branch", "--quiet")),
            [("git", "worktree", "remove", "--force", str(self.worktree)), DELETION_OF_THE_MILESTONE_BRANCH],
        )

    def test_should_remove_the_branch_whose_commits_a_rebase_rewrote_before_they_reached_the_main_branch(self):
        # Arrange
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")
        self.machine.answers[MILESTONE_BRANCH_FOUND_IN_MAIN] = ProcessAnswer(stdout=f"- {WAVE_HEAD}\n")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(DELETION_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_name_on_stderr_the_branch_of_the_closed_milestone_it_keeps_with_its_reason(self):
        # Arrange
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertIn(
            f"brigade tick: the branch integration/tides of tidepool kept at {WAVE_HEAD}:"
            " a commit outside the merged pull request\n",
            errors.getvalue(),
        )

    def test_should_name_the_branch_it_keeps_once_in_a_tick_of_several_rounds(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, CLOSE_OF_M4, CUT_OF_M5, CLOSE_OF_M5])
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")
        self.machine.answers[HEAD_OF_THE_REEFS_BRANCH] = ProcessAnswer(stdout=f"{REEFS_HEAD}\n")
        self.machine.answers[("git", "branch", "--quiet", "-D", "integration/reefs")] = ProcessAnswer()
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(errors.getvalue().count("the branch integration/tides of tidepool kept"), 1)

    def test_should_name_the_branch_it_keeps_once_across_ticks(self):
        # Arrange
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(errors.getvalue().count("the branch integration/tides of tidepool kept"), 1)

    def test_should_remove_nothing_of_the_branch_it_keeps(self):
        # Arrange
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertNotIn(DELETION_OF_THE_MILESTONE_BRANCH, self.machine.argvs)

    def test_should_name_the_branch_it_keeps_with_its_reason_on_a_dry_run(self):
        # Arrange
        self.machine.answers[MILESTONE_BRANCH_OUTSIDE_MAIN] = ProcessAnswer(stdout=f"{WAVE_HEAD}\n")

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {
                    "action": "KeepBranch",
                    "project": "tidepool",
                    "branch": "integration/tides",
                    "reason": "a commit outside the merged pull request",
                    "head": WAVE_HEAD,
                }
            ],
        )


AGENT_HEAD = "d1d1d1d"
LOCAL_BRANCHES = ("git", "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads")
BRANCHES_WITHIN = ("git", "for-each-ref", "--merged")
REFLOG = ("git", "reflog", "show")
DELETION_OF_THE_AGENT_BRANCH = ("git", "branch", "--quiet", "-D", "worktree-agent-d1")
MOVED_IN_SEPTEMBER = "worktree-agent-d1@{2026-09-01T09:00:00+00:00}\n"
SIGNAL_OF_THE_AGENT_BRANCH = Signal(
    id="6a16ffc7a2928dff63dfb7095c5b50fb6476e47cdc2e3d60d145b2858c14dacc",
    fingerprint="undated_branch:tidepool:worktree-agent-d1:d1d1d1d",
    kind="undated_branch",
    project="tidepool",
    count=1,
    age_s=0,
    status="new",
    evidence={
        "project": "tidepool",
        "branch": "worktree-agent-d1",
        "head": "d1d1d1d",
        "reason": "git no longer holds the date of its last move, so brigade cannot tell that it has not moved for"
        " seven days",
    },
)
PULL_REQUEST_OF_THE_AGENT_BRANCH = {
    "number": 7,
    "head": "worktree-agent-d1",
    "state": "merged",
    "head_sha": "c0ffee9",
    "base": "main",
}
STALE_AGENT_BRANCH_FACTS = {
    ("git", "rev-parse", "--verify", "--quiet", "refs/heads/worktree-agent-d1"): ProcessAnswer(
        stdout=f"{AGENT_HEAD}\n"
    ),
    ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "c0ffee9^{commit}"): ProcessAnswer(
        stdout="c0ffee9\n"
    ),
    ("git", "rev-list", AGENT_HEAD): ProcessAnswer(stdout=f"{AGENT_HEAD}\n"),
}


class AgentBranchDeletingRunnerDouble(ScriptedProcessRunner):
    def run(self, request):
        record = super().run(request)
        if request.argv == DELETION_OF_THE_AGENT_BRANCH:
            self.answers[LOCAL_BRANCHES] = ProcessAnswer(stdout="main\n")
        return record


class TickOfABranchAnAgentLeftTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)

    def create_runtime(self, forge: str, reflog: str, pull_requests: tuple[dict, ...] = ()) -> Runtime:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {
                "tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"), ("FORGE", forge)),
            },
            "TASK": {},
        }
        self.machine = AgentBranchDeletingRunnerDouble(
            {
                **MACHINE_ANSWERS,
                ("awawa", "status", "MILESTONE"): NO_ACTIVE_MILESTONE,
                LOCAL_BRANCHES: ProcessAnswer(stdout="main\nworktree-agent-d1\n"),
                BRANCHES_WITHIN: ProcessAnswer(stdout=f"{MAIN_HEAD} main\n{AGENT_HEAD} worktree-agent-d1\n"),
                REFLOG: ProcessAnswer(stdout=reflog),
            },
            fallback=create_corpus_double(corpus),
        )
        forge_double = create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
        forge_double.list_pull_requests = lambda request, runtime: {
            "schema_version": 1,
            "pull_requests": list(pull_requests),
        }
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=self.machine.run,
            resolve_plugin=create_plugin_resolution(TURN_COUNTING_PROBE, forge_double),
        )

    def test_should_remove_it_when_it_heads_no_pull_request_on_a_forge_or_off_it(self):
        for forge, main in [("github", "origin/main"), ("none", "main")]:
            with self.subTest(forge=forge):
                # Arrange
                runtime = self.create_runtime(forge, MOVED_IN_SEPTEMBER)

                # Act
                COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

                # Assert
                self.assertIn(DELETION_OF_THE_AGENT_BRANCH, self.machine.argvs)
                self.assertEqual(
                    select_argvs_opening_on(self.machine.argvs, BRANCHES_WITHIN)[0][: len(BRANCHES_WITHIN) + 1],
                    (*BRANCHES_WITHIN, main),
                )

    def test_should_print_it_among_the_leftovers_and_its_removal_among_the_decisions_of_a_dry_run(self):
        # Arrange
        runtime = self.create_runtime("none", MOVED_IN_SEPTEMBER)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            document["snapshot"]["leftovers"],
            [
                {
                    "project": "tidepool",
                    "branch": "worktree-agent-d1",
                    "head": "d1d1d1d",
                    "last_move": "2026-09-01T09:00:00Z",
                }
            ],
        )
        self.assertEqual(
            document["decisions"],
            [{"action": "RemoveLeftover", "project": "tidepool", "branch": "worktree-agent-d1", "worktree": None}],
        )

    def test_should_print_its_signal_among_the_decisions_of_a_dry_run_when_its_last_move_cannot_be_dated(self):
        # Arrange
        runtime = self.create_runtime("none", "")

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), runtime)

        # Assert
        self.assertEqual(
            document["decisions"],
            [
                {
                    "action": "SignalUndatedBranch",
                    "project": "tidepool",
                    "branch": "worktree-agent-d1",
                    "head": "d1d1d1d",
                }
            ],
        )

    def test_should_signal_it_once_across_ticks_when_its_last_move_cannot_be_dated(self):
        # Arrange
        runtime = self.create_runtime("none", "")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            read_inbox(runtime.paths.state_root, FIXED_NOW),
            (SIGNAL_OF_THE_AGENT_BRANCH,),
        )
        self.assertNotIn(DELETION_OF_THE_AGENT_BRANCH, self.machine.argvs)

    def test_should_leave_its_signal_dismissed_at_the_tick_that_follows_the_dismissal(self):
        # Arrange
        runtime = self.create_runtime("none", "")
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)
        [signal] = read_inbox(runtime.paths.state_root, FIXED_NOW)
        dismiss_signal(runtime.paths, FIXED_NOW, signal)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        [after_the_tick] = read_inbox(runtime.paths.state_root, FIXED_NOW)
        self.assertEqual(after_the_tick.status, "dismissed")

    def test_should_remove_it_once_stale_when_its_pull_request_holds_its_commits_rewritten(self):
        # Arrange
        runtime = self.create_runtime("github", "", (PULL_REQUEST_OF_THE_AGENT_BRANCH,))
        self.machine.answers.update(STALE_AGENT_BRANCH_FACTS)
        self.machine.answers[("git", "cherry", "c0ffee9", AGENT_HEAD)] = ProcessAnswer(stdout=f"- {AGENT_HEAD}\n")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(DELETION_OF_THE_AGENT_BRANCH, self.machine.argvs)
        self.assertEqual(read_inbox(runtime.paths.state_root, FIXED_NOW), ())

    def test_should_keep_it_stale_and_name_it_once_when_it_holds_a_commit_or_a_merge_commit_of_its_own(self):
        for case, found in [("a commit", f"+ {AGENT_HEAD}\n"), ("a merge commit", "")]:
            with self.subTest(case=case):
                # Arrange
                write_ledger(self.root, [])
                runtime = self.create_runtime("github", "", (PULL_REQUEST_OF_THE_AGENT_BRANCH,))
                self.machine.answers.update(STALE_AGENT_BRANCH_FACTS)
                self.machine.answers[("git", "cherry")] = ProcessAnswer(stdout=found)
                errors = io.StringIO()

                # Act
                with contextlib.redirect_stderr(errors):
                    COMMAND.run(Namespace(log_file=None, mode="once"), runtime)
                    COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

                # Assert
                self.assertEqual(
                    errors.getvalue().count(
                        "brigade tick: the branch worktree-agent-d1 of tidepool kept at d1d1d1d:"
                        " a commit outside the merged pull request\n"
                    ),
                    1,
                )
                self.assertNotIn(DELETION_OF_THE_AGENT_BRANCH, self.machine.argvs)


MILESTONE_PULL_REQUEST_OPEN = {**INTEGRATION_PULL_REQUEST_OPEN_INTO_MAIN, "number": 77}
MILESTONE_M4_WITH_ITS_SUBJECT = (("STATUS", "active"), ("TITLE", "Tides"), ("SUBJECT", "chart the tides"))
TITLE_OF_WHAT_THE_MILESTONE_DELIVERS = "feat: chart the tides (M4)"
MILESTONE_PR_DESCRIBED_AT_THE_HEAD = {
    "schema_version": 1,
    "ts": "2026-10-18T14:00:00Z",
    "event": "milestone.pr_described",
    "project": "tidepool",
    "milestone": "M4",
    "pr": 77,
    "head": "8885daa",
    "login": "tidepool-cli",
}
OPENING_OF_THE_PULL_REQUEST_OF_M4 = (MILESTONE_PR_OPENED, MILESTONE_PR_DESCRIBED_AT_THE_HEAD)


class DescribingForgeDouble(OpeningForgeDouble):
    def __init__(self, titles: dict):
        super().__init__({MILESTONE_BRANCH: MILESTONE_PULL_REQUEST_OPEN})
        self.titles = titles
        self.edited = []

    def read_pull_request(self, request: dict, runtime) -> dict:
        return {"schema_version": 1, "pull_request": {**PULL_REQUEST_DETAILS, "title": self.titles[request["number"]]}}

    def edit_pull_request(self, request: dict, runtime) -> dict:
        self.edited.append(request)
        return {"schema_version": 1}


class RepositoryMissingTheHeadPushedOnTheForgeDouble:
    def __init__(self, run_process):
        self.run_process = run_process
        self.holds_the_head = False

    def push_the_head_on_the_forge(self) -> None:
        self.holds_the_head = False

    def run(self, request: ProcessRequest) -> ProcessRecord:
        if request.argv[:2] == ("git", "fetch") and MILESTONE_BRANCH in request.argv:
            self.holds_the_head = True
        if (
            request.argv[:2] == ("git", "rev-parse")
            and request.argv[-1] == f"{WAVE_HEAD}^{{commit}}"
            and not self.holds_the_head
        ):
            return answer(request, "", 1)
        return self.run_process(request)


class ForgeMovingTheHeadOfTheMilestoneDouble(DescribingForgeDouble):
    def __init__(self, titles: dict, repository: RepositoryMissingTheHeadPushedOnTheForgeDouble):
        super().__init__(titles)
        self.repository = repository

    def find_pull_request(self, request: dict, runtime) -> dict:
        self.repository.push_the_head_on_the_forge()
        return super().find_pull_request(request, runtime)


class TickDescribingThePullRequestOfAMilestoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        write_ledger(
            self.root, [WAVE_STARTED, _record_task_state("merged"), CUT_OF_M4, WAVE_CLOSED, MILESTONE_PR_OPENED]
        )

    def _create_machine(self):
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "github"))},
            "TASK": {"T7": TASK_DELIVERED},
            "MILESTONE": {"M4": MILESTONE_M4_WITH_ITS_SUBJECT},
        }
        return create_machine_double(
            corpus, {**MACHINE_OUTPUTS, **WAVE_TREE_HOLDING_T7_IMPLEMENTED_OUTPUTS, ("git", "ls-remote"): ""}
        )

    def _create_runtime(self, forge: DescribingForgeDouble, run_process=None) -> Runtime:
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=run_process or self._create_machine(),
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )

    def _read_last_event(self) -> dict:
        return json.loads(
            (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()[-1]
        )

    def test_should_retitle_the_pull_request_of_the_milestone_by_what_its_head_delivers(self):
        # Arrange
        forge = DescribingForgeDouble({77: "chore(milestone): merge the milestone M4 into main"})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(
            forge.edited,
            [
                {
                    "repository": str(self.repository),
                    "number": 77,
                    "title": TITLE_OF_WHAT_THE_MILESTONE_DELIVERS,
                    "environment": {},
                }
            ],
        )
        self.assertEqual(self._read_last_event(), {**MILESTONE_PR_DESCRIBED_AT_THE_HEAD, "ts": ANY})

    def test_should_fetch_the_branch_of_the_milestone_to_read_a_head_pushed_on_the_forge_since_the_last_fetch(self):
        # Arrange
        repository = RepositoryMissingTheHeadPushedOnTheForgeDouble(self._create_machine())
        forge = ForgeMovingTheHeadOfTheMilestoneDouble(
            {77: "chore(milestone): merge the milestone M4 into main"}, repository
        )

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge, repository.run))

        # Assert
        self.assertEqual(
            forge.edited,
            [
                {
                    "repository": str(self.repository),
                    "number": 77,
                    "title": TITLE_OF_WHAT_THE_MILESTONE_DELIVERS,
                    "environment": {},
                }
            ],
        )
        self.assertEqual(self._read_last_event(), {**MILESTONE_PR_DESCRIBED_AT_THE_HEAD, "ts": ANY})

    def test_should_record_the_head_described_without_retitling_a_pull_request_already_titled_so(self):
        # Arrange
        forge = DescribingForgeDouble({77: TITLE_OF_WHAT_THE_MILESTONE_DELIVERS})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(forge.edited, [])
        self.assertEqual(self._read_last_event(), {**MILESTONE_PR_DESCRIBED_AT_THE_HEAD, "ts": ANY})

    def test_should_describe_no_head_already_described(self):
        # Arrange
        write_ledger(
            self.root,
            [
                WAVE_STARTED,
                _record_task_state("merged"),
                CUT_OF_M4,
                WAVE_CLOSED,
                MILESTONE_PR_OPENED,
                MILESTONE_PR_DESCRIBED_AT_THE_HEAD,
            ],
        )
        forge = DescribingForgeDouble({77: "chore: an older title"})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(forge))

        # Assert
        self.assertEqual(forge.edited, [])
        self.assertEqual(self._read_last_event(), MILESTONE_PR_DESCRIBED_AT_THE_HEAD)

    def test_should_print_the_describe_with_its_milestone_its_pull_request_and_its_head_on_a_dry_run(self):
        # Arrange
        forge = DescribingForgeDouble({77: "chore: an older title"})

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self._create_runtime(forge))

        # Assert
        self.assertIn(
            {
                "action": "DescribeMilestonePullRequest",
                "project": "tidepool",
                "milestone": "M4",
                "branch": "integration/tides",
                "pr": 77,
                "head": "8885daa",
            },
            document["decisions"],
        )


class TickPreflightingATaskDeliveredWithoutAForgeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        delivered_run = {**create_run_record(FIRST_RUN, WAVE, "T7"), "project": "tidepool"}
        write_run(self.root / "state", delivered_run, create_run_result(FIRST_RUN, "done", "2026-10-18T10:30:00Z"))
        delivered = {**create_run_result(FIRST_RUN, "done", "2026-10-18T10:30:00Z"), "wave": WAVE, "task": "T7"}
        self.delivered = delivered
        profiled = create_unread_profile(FIRST_RUN, "2026-10-18T10:30:00Z", finished_at="2026-10-18T10:30:00Z")
        write_ledger(self.root, [WAVE_STARTED, _record_task_state("running"), profiled, delivered])
        self.worktree = self.repository / ".brigade" / "worktrees" / "T7"
        self.spawn = SpawnRecorderDouble()

    def _create_runtime(self, acceptance_outputs: dict) -> Runtime:
        project = (
            ("PATH", str(self.repository)),
            ("MAIN", "main"),
            ("FORGE", "none"),
        )
        corpus = {"STUDY": PAUSED_BUILT_IN_STUDIES, "PROJECT": {"tidepool": project}, "TASK": {"T7": TASK_DELIVERED}}
        recipes = create_recipe_outputs(
            self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD, {"acceptance": (("python3", "-m", "unittest"),)}
        )
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, {**MACHINE_OUTPUTS, **recipes, **acceptance_outputs}),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)),
                self.root,
            ),
        )

    def _read_events_of_the_tick(self) -> list[dict]:
        events = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        return list(map(json.loads, events[4:]))

    def test_should_hold_for_verification_the_head_its_build_run_delivered_once_its_acceptance_passes(self):
        # Arrange
        passing_acceptance = {("python3", "-m", "unittest"): "Ran 412 tests in 9.1s\n\nOK\n"}
        runtime = self._create_runtime(passing_acceptance)

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(
            self._read_events_of_the_tick(),
            [
                {
                    "schema_version": 2,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.preflighted",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "head": "8885daa",
                    "checks": [
                        {"name": "ancestry", "result": "ok", "findings": []},
                        {
                            "name": "acceptance",
                            "result": "ok",
                            "findings": [],
                            "commands": [{"command": "python3 -m unittest", "exit_code": 0}],
                        },
                        {
                            "name": "corpus",
                            "result": "ok",
                            "findings": [],
                            "commands": [
                                {"command": "awawa fmt --check .", "exit_code": 0},
                                {"command": "awawa lint --strict .", "exit_code": 0},
                            ],
                        },
                        {"name": "promotion", "result": "ok", "findings": []},
                        {"name": "untouched_files", "result": "ok", "findings": []},
                        {"name": "privacy", "result": "ok", "findings": []},
                        {
                            "name": "size",
                            "result": "info",
                            "findings": ["0 files", "0 lines", "0 packages", "0 layers"],
                        },
                    ],
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "verifying",
                },
            ],
        )

    def test_should_launch_the_verification_of_its_delivered_head_naming_no_pull_request(self):
        # Arrange
        self.worktree.mkdir(parents=True)
        preflighted = {**TASK_PREFLIGHTED_AT_THE_HEAD, "pr": None}
        write_ledger(
            self.root,
            [WAVE_STARTED, _record_task_state("running"), self.delivered, preflighted, _record_task_state("verifying")],
        )
        no_acceptance_run = {}

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(no_acceptance_run))

        # Assert
        self.assertEqual(
            self.spawn.argvs,
            [
                (
                    "run",
                    "start",
                    "review-pr",
                    "task=@TASK.T7",
                    "--slot",
                    "review",
                    "--cwd",
                    str(self.worktree),
                    "--project",
                    "tidepool",
                    "--wave",
                    "tidepool_w16",
                    "--task",
                    "T7",
                    "--run-id",
                    ANY,
                )
            ],
        )


FORGELESS_RUN = "20261018T100000Z-e5f6a7"
NO_MILESTONE_TASK = (("TITLE", "Tide table"), ("TYPE", "feat"), ("STATUS", "implemented"))
VERDICT_OFF_A_FORGE = {
    "schema_version": 1,
    "ts": "2026-10-18T11:45:00Z",
    "event": "task.verdict",
    "project": "tidepool",
    "wave": "tidepool_w16",
    "task": "T7",
    "head": "8885daa",
    "verdict": "pass",
    "findings": [],
    "login": None,
}
MILESTONE_REPORTED_ON_M4 = {
    "schema_version": 1,
    "ts": "2026-10-18T12:00:00Z",
    "event": "milestone.reported",
    "project": "tidepool",
    "milestone": "M4",
    "run": FORGELESS_RUN,
    "login": None,
}
REPORT_ORDER_DONE = {
    "schema_version": 1,
    "ts": "2026-10-18T12:05:00Z",
    "event": "order.done",
    "project": "tidepool",
    "kind": "study",
    "order": None,
    "run": FORGELESS_RUN,
}
TO_MAIN_NOT_MERGED = {("git", "merge-base", "--is-ancestor"): ProcessAnswer(exit_code=1)}
POLICY_OF_NO_AUTO_MERGE = {"tidepool_policy": (("PROJECT", "@PROJECT.tidepool"), ("AUTO_MERGE", "none"))}
MERGE_AND_TREE_OUTPUTS = {
    ("git", "merge", "--quiet"): "",
    ("git", "reset"): "",
}


class TickEndingATaskOfAProjectWithoutAForgeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CONFIGURATION_OF_A_TWO_DAY_STALL, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        self.repository = self.root / "tidepool"
        write_run(
            self.root / "state",
            {**create_run_record(FIRST_RUN, WAVE, "T7"), "project": "tidepool"},
            create_run_result(FIRST_RUN, "done", "2026-10-18T10:30:00Z"),
        )
        self.delivered = {**create_run_result(FIRST_RUN, "done", "2026-10-18T10:30:00Z"), "wave": WAVE, "task": "T7"}
        self.profiled = create_unread_profile(FIRST_RUN, "2026-10-18T10:30:00Z", finished_at="2026-10-18T10:30:00Z")
        self.verified_events = [
            WAVE_STARTED,
            _record_task_state("running"),
            self.profiled,
            self.delivered,
            {**TASK_PREFLIGHTED_AT_THE_HEAD, "pr": None},
            _record_task_state("verifying"),
            VERDICT_OFF_A_FORGE,
            _record_task_state("verified"),
        ]

    def _create_runtime(
        self, task: tuple, answers: dict, milestones: dict | None = None, policies: dict | None = None
    ) -> Runtime:
        project = (("PATH", str(self.repository)), ("MAIN", "main"), ("FORGE", "none"))
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": project},
            "TASK": {"T7": task},
            "MILESTONE": milestones or {},
            "POLICY": policies or {},
        }
        machine = create_machine_double(corpus, {**MACHINE_OUTPUTS, **MERGE_AND_TREE_OUTPUTS})
        machine.__self__.answers.update(answers)
        return create_test_runtime(
            create_test_paths(self.root),
            run_process=machine,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)),
                self.root,
            ),
        )

    def _write_events(self, events: list[dict]) -> int:
        write_ledger(self.root, events)
        return len(events)

    def _read_events_since(self, written: int) -> list[dict]:
        events = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        return list(map(json.loads, events[written:]))

    def test_should_record_the_merge_with_no_pull_request_and_close_its_wave_with_none(self):
        # Arrange
        written = self._write_events([CUT_OF_M4, *self.verified_events])
        no_other_answer = {}

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(TASK_DELIVERED, no_other_answer))

        # Assert
        self.assertEqual(
            self._read_events_since(written)[:3],
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "pr.merged",
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "rounds": 1,
                    "login": None,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "merged",
                },
                {"schema_version": 1, "ts": "2026-10-19T09:00:00Z", "event": "wave.closed", "wave": "tidepool_w16"},
            ],
        )

    def test_should_merge_the_task_head_into_a_worktree_of_the_branch_of_its_milestone(self):
        # Arrange
        self._write_events([CUT_OF_M4, *self.verified_events])
        runtime = self._create_runtime(TASK_DELIVERED, {})

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertIn(
            ("git", "merge", "--quiet", "-m", "merge @TASK.T7 into integration/tides", "8885daa"),
            runtime.run_process.__self__.argvs,
        )

    def test_should_park_a_task_whose_merge_conflicts(self):
        # Arrange
        written = self._write_events([CUT_OF_M4, *self.verified_events])
        conflict = {("git", "merge", "--quiet"): ProcessAnswer(exit_code=1)}

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(TASK_DELIVERED, conflict))

        # Assert
        parked = self._read_events_since(written)[0]
        self.assertEqual(
            parked,
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "event": "task.parked",
                "wave": "tidepool_w16",
                "task": "T7",
                "reason": "the merge into integration/tides conflicted",
                "blockers": [],
            },
        )

    def test_should_open_the_worktree_of_its_milestone_and_name_the_merge_under_no_auto_merge(self):
        # Arrange
        written = self._write_events([CUT_OF_M4, *self.verified_events])
        runtime = self._create_runtime(TASK_DELIVERED, TO_MAIN_NOT_MERGED, policies=POLICY_OF_NO_AUTO_MERGE)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        worktree = f"{self.repository}/.brigade/worktrees/integration-tides"
        self.assertEqual(document["merge_commands"], [f"git -C {worktree} merge feature/T7-tide-table"])
        self.assertIn(
            ("git", "worktree", "add", "--quiet", worktree, "integration/tides"),
            runtime.run_process.__self__.argvs,
        )
        self.assertEqual(self._read_events_since(written), [])

    def test_should_name_the_worktree_already_holding_its_milestone_branch_and_open_none_under_no_auto_merge(self):
        # Arrange
        self._write_events([CUT_OF_M4, *self.verified_events])
        holding_the_branch = ProcessAnswer(
            stdout="worktree /srv/elsewhere\0HEAD 8885daa\0branch refs/heads/integration/tides\0\0"
        )
        answers = {**TO_MAIN_NOT_MERGED, ("git", "worktree", "list"): holding_the_branch}
        runtime = self._create_runtime(TASK_DELIVERED, answers, policies=POLICY_OF_NO_AUTO_MERGE)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["merge_commands"], ["git -C /srv/elsewhere merge feature/T7-tide-table"])
        self.assertNotIn(
            (
                "git",
                "worktree",
                "add",
                "--quiet",
                f"{self.repository}/.brigade/worktrees/integration-tides",
                "integration/tides",
            ),
            runtime.run_process.__self__.argvs,
        )

    def test_should_record_merged_a_task_once_its_head_is_an_ancestor_of_its_milestone_branch_under_no_auto_merge(self):
        # Arrange
        written = self._write_events([CUT_OF_M4, *self.verified_events])
        in_the_milestone_branch = {("git", "merge-base", "--is-ancestor"): ProcessAnswer()}
        runtime = self._create_runtime(TASK_DELIVERED, in_the_milestone_branch, policies=POLICY_OF_NO_AUTO_MERGE)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(self._read_events_since(written)[0]["state"], "merged")
        self.assertEqual(document["merge_commands"], [])
        self.assertIn(
            ("git", "merge-base", "--is-ancestor", "8885daa", "integration/tides"),
            runtime.run_process.__self__.argvs,
        )

    def test_should_name_the_command_merging_a_task_of_no_milestone_and_record_nothing(self):
        # Arrange
        written = self._write_events(self.verified_events)
        runtime = self._create_runtime(NO_MILESTONE_TASK, TO_MAIN_NOT_MERGED)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["merge_commands"], [f"git -C {self.repository} merge feature/T7-tide-table"])
        self.assertEqual(self._read_events_since(written), [])

    def test_should_name_the_merge_commands_on_stderr_in_a_loop(self):
        # Arrange
        self._write_events(self.verified_events)
        runtime = self._create_runtime(NO_MILESTONE_TASK, TO_MAIN_NOT_MERGED)
        request = Namespace(
            log_file=None, mode=LOOP_MODE, create_runtime=_create_round_factory([(runtime, signal.SIGTERM)])
        )
        stderr = io.StringIO()

        # Act
        with contextlib.redirect_stderr(stderr):
            COMMAND.run(request, runtime)

        # Assert
        self.assertIn(
            f"brigade tick: to merge: git -C {self.repository} merge feature/T7-tide-table\n", stderr.getvalue()
        )

    def test_should_record_merged_a_task_of_no_milestone_the_user_merged_into_main(self):
        # Arrange
        written = self._write_events(self.verified_events)
        merged_into_main = {("git", "merge-base", "--is-ancestor"): ProcessAnswer()}

        # Act
        document = COMMAND.run(
            Namespace(log_file=None, mode="once"), self._create_runtime(NO_MILESTONE_TASK, merged_into_main)
        )

        # Assert
        self.assertEqual(self._read_events_since(written)[0]["state"], "merged")
        self.assertEqual(document["merge_commands"], [])

    def test_should_name_the_command_merging_a_reported_milestone_into_main(self):
        # Arrange
        self._write_events([CUT_OF_M4, self.profiled, MILESTONE_REPORTED_ON_M4, REPORT_ORDER_DONE])
        runtime = self._create_runtime(TASK_DELIVERED, TO_MAIN_NOT_MERGED)

        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="once"), runtime)

        # Assert
        self.assertEqual(document["merge_commands"], [f"git -C {self.repository} merge integration/tides"])

    def test_should_close_the_milestone_with_no_pull_request_once_its_branch_is_in_main(self):
        # Arrange
        written = self._write_events([CUT_OF_M4, self.profiled, MILESTONE_REPORTED_ON_M4, REPORT_ORDER_DONE])
        branch_in_main = {("git", "merge-base", "--is-ancestor"): ProcessAnswer()}

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(TASK_DELIVERED, branch_in_main))

        # Assert
        self.assertEqual(
            self._read_events_since(written),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "milestone.closed",
                    "project": "tidepool",
                    "milestone": "M4",
                }
            ],
        )

    def test_should_order_the_report_of_its_milestone_without_the_pull_requests(self):
        # Arrange
        self._write_events([CUT_OF_M4, *self.verified_events])

        # Act
        COMMAND.run(Namespace(log_file=None, mode="once"), self._create_runtime(TASK_DELIVERED, {}))

        # Assert
        report_run = next((self.root / "state" / "runs").glob("*/order.json"))
        self.assertEqual(
            json.loads(report_run.read_text())["order"]["params"],
            [
                (
                    'milestone={"project": "tidepool", "milestone": "M4", "branch": "integration/tides",'
                    ' "waves": ["tidepool_w16"], "tasks": ["T7"], "reads_pull_requests": false}'
                )
            ],
        )


PARKED_T7 = {
    "schema_version": 1,
    "ts": "2026-10-19T08:00:00Z",
    "event": "task.parked",
    "wave": "tidepool_w16",
    "task": "T7",
    "reason": "its run ended blocked",
    "blockers": [],
}
PARKED_WAVE_LINE = (
    "wave tidepool_w16 parked: forge_account; it resumes by itself once the forge account answers,"
    " or by brigade wave resume tidepool_w16"
)


class TickNamingTheTasksItDoesNotLaunchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(CLIENT_AND_DOCUMENT_CONFIGURATION, encoding="utf-8")
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {"tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"))},
            "TASK": {"T7": TASK_TO_DELIVER},
            "MILESTONE": {"M4": MILESTONE_M4},
        }
        machine = ScriptedProcessRunner(MACHINE_ANSWERS, fallback=create_corpus_double(corpus))
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=machine.run,
            spawn_process=SpawnRecorderDouble().spawn,
            resolve_plugin=create_plugin_resolution(
                TURN_COUNTING_PROBE, create_forge(NO_PULL_REQUEST, NO_DETAILS_ASKED)
            ),
        )
        write_ledger(self.root, [CUT_OF_M4, WAVE_STARTED_ON_T7_AS_ITS_RUN_READ, PARKED_T7, PAUSED_ON_THE_FORGE_ACCOUNT])

    def test_should_name_the_task_its_parked_wave_holds_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(
            document["tasks_not_launched"],
            [{"project": "tidepool", "wave": "tidepool_w16", "task": "T7", "cause": PARKED_WAVE_LINE}],
        )

    def test_should_name_a_task_whose_launch_is_on_hold_among_the_tasks_not_launched_and_raise_no_stall(self):
        # Arrange
        failed = {
            **COLLECTION_FAILED_AT_TEN_TO_NINE,
            "action": "LaunchTask",
            "project": "tidepool",
            "wave": "tidepool_w16",
            "task": "T7",
            "branch": "integration/tides",
            "error": "git worktree add exited 128",
        }
        write_ledger(self.root, [CUT_OF_M4, WAVE_STARTED_ON_T7_AS_ITS_RUN_READ, failed, failed, failed])

        # Act
        document = COMMAND.run(ONCE, self.runtime)

        # Assert
        self.assertEqual(document["actions_applied"], 0)
        self.assertEqual(document["actions_failed"], 0)
        self.assertEqual(
            json.loads((self.root / "state" / "tasks-not-launched.json").read_text(encoding="utf-8"))["tasks"],
            [
                {
                    "project": "tidepool",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "cause": "its launch failed 3 times in a row, brigade tries again at 2026-10-19T09:50:00Z",
                }
            ],
        )

    def test_should_replace_at_the_end_of_a_full_tick_the_tasks_not_launched_with_its_instant(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4, WAVE_STARTED_ON_T7_AS_ITS_RUN_READ, PAUSED_ON_THE_CLIENT_LOGIN])
        reading = self.root / "state" / "tasks-not-launched.json"
        reading.write_text('{"an": "earlier reading"}', encoding="utf-8")

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(
            json.loads(reading.read_text(encoding="utf-8")),
            {
                "schema_version": 1,
                "ts": "2026-10-19T09:00:00Z",
                "tasks": [
                    {
                        "project": "tidepool",
                        "wave": "tidepool_w16",
                        "task": "T7",
                        "cause": "wave tidepool_w16 parked: client_login;"
                        " it waits for brigade wave resume tidepool_w16",
                    }
                ],
            },
        )

    def test_should_leave_the_tasks_not_launched_as_they_are_when_the_tick_stands_down(self):
        # Arrange
        reading = self.root / "state" / "tasks-not-launched.json"
        reading.write_text('{"an": "earlier reading"}', encoding="utf-8")
        lock = self.root / "state" / "locks" / "tick.lock"
        lock.parent.mkdir(parents=True)

        # Act
        with lock.open("a") as held, contextlib.suppress(StandingDown):
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            COMMAND.run(Namespace(log_file=None, mode="once"), self.runtime)

        # Assert
        self.assertEqual(reading.read_text(encoding="utf-8"), '{"an": "earlier reading"}')

    def test_should_leave_the_tasks_not_launched_as_they_are_on_a_dry_run(self):
        # Arrange
        reading = self.root / "state" / "tasks-not-launched.json"
        reading.write_text('{"an": "earlier reading"}', encoding="utf-8")

        # Act
        COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(reading.read_text(encoding="utf-8"), '{"an": "earlier reading"}')

    def test_should_print_the_halt_of_the_parked_wave_on_a_dry_run(self):
        # Act
        document = COMMAND.run(Namespace(log_file=None, mode="dry-run"), self.runtime)

        # Assert
        self.assertEqual(document["halted_waves"], [{"wave": "tidepool_w16", "halt": PARKED_WAVE_LINE}])


UNAVAILABLE_LATER_TODAY = {**FORGE_ACCOUNT_UNAVAILABLE, "ts": "2026-10-19T23:00:00Z", "login": "tidepool-cli"}
THREE_FORGE_ATTEMPTS = "forge_attempts = 3\n"
BUILD_AND_CLI_BOUND_TO_ONE_ACCOUNT = '[forge_accounts]\nbuild = "tidepool-cli"\ncli = "tidepool-cli"\n'


NO_OTHER_PROJECT = {}
TOKEN_REQUEST_OF_THE_CLI = {"schema_version": 1, "login": "tidepool-cli"}


class TickOfAWaveParkedOnTheForgeAccountTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        (self.root / "config" / "config.toml").write_text(
            CLIENT_AND_DOCUMENT_CONFIGURATION + THREE_FORGE_ATTEMPTS + BUILD_AND_CLI_BOUND_TO_ONE_ACCOUNT,
            encoding="utf-8",
        )
        (self.root / "cache" / "refs" / "tidepool" / WAVE_HEAD).mkdir(parents=True)
        (self.root / "tidepool" / ".brigade" / "worktrees" / "T7").mkdir(parents=True)
        self.spawn = SpawnRecorderDouble()
        self.stderr = io.StringIO()

    def _park_the_wave(self, park: dict = PAUSED_ON_THE_FORGE_ACCOUNT) -> None:
        create_test_paths(self.root).forge_account_file.unlink(missing_ok=True)
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED, UNAVAILABLE_LATER_TODAY, park])

    def _run(self, forge: ForgeDouble, mode: str = "once", other_projects: dict = NO_OTHER_PROJECT) -> dict:
        corpus = {
            "STUDY": PAUSED_BUILT_IN_STUDIES,
            "PROJECT": {
                "tidepool": (("PATH", str(self.root / "tidepool")), ("MAIN", "main"), ("FORGE", "github")),
                **other_projects,
            },
            "TASK": {"T7": TASK_TO_DELIVER},
        }
        runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(corpus, MACHINE_OUTPUTS),
            spawn_process=self.spawn.spawn,
            resolve_plugin=_resolve_the_collectors_beside(
                create_plugin_resolution(TURN_COUNTING_PROBE, forge), self.root
            ),
        )
        with redirect_stderr(self.stderr):
            return COMMAND.run(Namespace(log_file=None, mode=mode), runtime)

    def _read_events(self) -> list[dict]:
        lines = (self.root / "state" / "ledger" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        return list(map(json.loads, lines))

    def test_should_resume_the_wave_and_launch_its_task_in_the_tick_to_which_the_account_answers(self):
        # Arrange
        self._park_the_wave()

        # Act
        ticked = self._run(create_account_forge(TOKEN_OF_THE_CLI, ACCOUNT_OF_THE_CLI))

        # Assert
        self.assertEqual(
            self._read_events()[4:],
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "wave.resumed",
                    "wave": "tidepool_w16",
                    "reason": "forge_account",
                    "by_tick": True,
                },
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "task.state",
                    "wave": "tidepool_w16",
                    "task": "T7",
                    "state": "running",
                },
            ],
        )
        self.assertEqual(len(self.spawn.argvs), 1)
        self.assertIn("task=@TASK.T7", self.spawn.argvs[0])
        self.assertEqual(ticked["actions_applied"], 4)

    def test_should_ask_the_account_once_per_login_in_the_tick(self):
        # Arrange
        rows = [
            ("a token not given", NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI, 0),
            ("a refused token", TOKEN_OF_THE_CLI, REFUSED_ACCOUNT, 1),
            ("an answering account", TOKEN_OF_THE_CLI, ACCOUNT_OF_THE_CLI, 1),
        ]
        for name, environment, account, sent in rows:
            with self.subTest(name):
                self._park_the_wave()
                forge = create_account_forge(environment, account)

                # Act
                self._run(forge)

                # Assert
                self.assertEqual(forge.list_requests("read_login_environment"), [TOKEN_REQUEST_OF_THE_CLI])
                self.assertEqual(len(forge.list_requests("describe_account")), sent)

    def test_should_keep_the_wave_parked_and_end_the_tick_with_no_event_while_the_account_does_not_answer(self):
        # Arrange
        self._park_the_wave()

        # Act
        ticked = self._run(create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI))

        # Assert
        self.assertEqual(self._read_events()[4:], [])
        self.assertEqual(self.spawn.argvs, [])
        self.assertEqual(ticked["actions_applied"], 0)
        self.assertEqual(ticked["actions_failed"], 0)
        self.assertIn(
            "brigade tick: the project tidepool skipped: the login of its forge account does not answer\n",
            self.stderr.getvalue(),
        )

    def test_should_start_its_counts_again_while_the_account_does_not_answer_though_no_wave_is_open(self):
        # Arrange
        write_ledger(self.root, [UNAVAILABLE_LATER_TODAY])
        sleep_record_file = self.root / "state" / "sleep.json"
        write_json_atomically(sleep_record_file, SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=2).to_document())

        # Act
        self._run(create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI))

        # Assert
        self.assertEqual(read_sleep_record(sleep_record_file).ticks_at_rest, 0)

    def test_should_go_on_with_a_project_on_no_forge_while_the_account_does_not_answer(self):
        # Arrange
        self._park_the_wave()
        meadow = {
            "meadow": (("PATH", str(self.root / "meadow")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        }

        # Act
        self._run(create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI), "dry-run", meadow)

        # Assert
        self.assertNotIn("the project meadow skipped", self.stderr.getvalue())

    def test_should_ask_the_account_of_the_forges_alone_beside_a_project_on_no_forge(self):
        # Arrange
        self._park_the_wave()
        meadow = {
            "meadow": (("PATH", str(self.root / "meadow")), ("MAIN", "main"), ("FORGE", "none"), ("STATUS", "paused"))
        }
        forge = create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI)

        # Act
        self._run(forge, other_projects=meadow)

        # Assert
        self.assertEqual(forge.requests, [ForgeRequest("read_login_environment", TOKEN_REQUEST_OF_THE_CLI)])

    def test_should_ask_nothing_on_a_dry_run_while_the_account_does_not_answer(self):
        # Arrange
        self._park_the_wave()
        forge = create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI)

        # Act
        document = self._run(forge, mode="dry-run")

        # Assert
        self.assertEqual(forge.requests, [])
        self.assertEqual(document["decisions"], [])
        self.assertEqual(self._read_events()[4:], [])

    def test_should_leave_as_it_is_an_action_on_hold_of_a_project_skipped_for_its_silent_login(self):
        # Arrange
        failed = {
            **COLLECTION_FAILED_AT_TEN_TO_NINE,
            "project": "tidepool",
            "action": "LaunchTask",
            "wave": "tidepool_w16",
            "task": "T7",
        }
        silent = create_account_forge(NO_TOKEN_GIVEN, ACCOUNT_OF_THE_CLI)
        write_ledger(self.root, [WAVE_STARTED, UNAVAILABLE_LATER_TODAY, PAUSED_ON_THE_FORGE_ACCOUNT, *[failed] * 3])

        # Act
        self._run(silent)

        # Assert
        self.assertEqual(self._read_events()[6:], [])
        (held,) = self._run(silent, mode="dry-run")["actions_on_hold"]
        self.assertEqual(held["failures"], 3)

    def test_should_leave_parked_a_wave_parked_on_the_client_login(self):
        # Arrange
        write_ledger(self.root, [CUT_OF_M4_ON_THE_WAVE_BRANCH, WAVE_STARTED, PAUSED_ON_THE_CLIENT_LOGIN])

        # Act
        self._run(create_account_forge(TOKEN_OF_THE_CLI, ACCOUNT_OF_THE_CLI))

        # Assert
        self.assertEqual(
            self._read_events()[3:],
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "inbox.recorded",
                    "kind": "stall",
                    "fingerprint": "stall:tidepool:tidepool_w16:T7",
                    "project": "tidepool",
                }
            ],
        )
        self.assertEqual(self.spawn.argvs, [])

    def test_should_ask_nothing_before_the_operational_corpus_is_written(self):
        # Arrange
        self._park_the_wave()
        (self.root / "config" / "_schema.awawa").unlink()
        forge = create_account_forge(TOKEN_OF_THE_CLI, ACCOUNT_OF_THE_CLI)

        # Act
        self._run(forge)

        # Assert
        self.assertEqual(forge.requests, [])
