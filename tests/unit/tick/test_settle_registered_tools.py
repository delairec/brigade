import contextlib
import dataclasses
import io
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.read_inbox import read_inbox
from brigade.ledger.read_ledger import read_ledger
from brigade.ledger.tick_woken import TickWoken
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.settle_registered_tools import settle_registered_tools
from brigade.tick.sleep_record import Sleep, SleepRecord
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.write_machine_configuration import write_machine_configuration

FIVE_MINUTES_LATER = datetime(2026, 10, 19, 9, 5, tzinfo=UTC)
ASLEEP = SleepRecord(sleep=Sleep(since="2026-10-19T06:00:00Z", count=3, reason="nothing_left"))


class SettleRegisteredToolsTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root, executable_search_path=f"{self.root}/bin")
        self.runtime = create_test_runtime(self.paths)
        self.later = dataclasses.replace(self.runtime, now=FIVE_MINUTES_LATER)
        self.gone = f"{self.root}/versions/v1/bin/node"
        self.configuration = write_machine_configuration(self.paths, f'[tools]\nnode = "{self.gone}"\n')

    def install(self, version: str) -> str:
        return str(create_executable(self.root / "versions" / version / "bin" / "node"))

    def settle(self, runtime) -> str:
        with contextlib.redirect_stderr(io.StringIO()) as log:
            settle_registered_tools(runtime)
        return log.getvalue()

    def read_signals(self) -> tuple:
        return read_inbox(self.paths.state_root, FIVE_MINUTES_LATER)


class SettleRegisteredToolsFoundTest(SettleRegisteredToolsTestCase):
    def test_should_name_in_the_log_each_tool_with_its_path_and_what_it_overrides(self):
        # Arrange
        self.install("v1")
        create_executable(self.root / "bin" / "node")

        # Act
        log = self.settle(self.runtime)

        # Assert
        self.assertEqual(log, f"brigade tick: node is {self.gone}, which overrides {self.root}/bin/node on the PATH\n")
        self.assertEqual(self.read_signals(), ())

    def test_should_leave_a_configuration_that_cannot_be_read_to_the_tick(self):
        # Arrange
        self.configuration.write_text("[tools\n", encoding="utf-8")

        # Act
        log = self.settle(self.runtime)

        # Assert
        self.assertEqual(log, "")


class SettleARegisteredToolGoneWithoutACandidateTest(SettleRegisteredToolsTestCase):
    def test_should_record_one_signal_naming_the_command_that_registers_it_again(self):
        # Act
        self.settle(self.runtime)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(signal.kind, "tool_gone")
        self.assertEqual(signal.fingerprint, "tool_gone:node:2026-10-19T09:00:00Z")
        self.assertEqual(
            signal.evidence,
            {
                "registered_tool": {
                    "name": "node",
                    "path": self.gone,
                    "replaced_by": None,
                    "command": "brigade tool add node <path>",
                    "candidates": [],
                }
            },
        )

    def test_should_ask_nothing_in_the_log_when_nothing_beside_the_path_replaces_it(self):
        # Act
        log = self.settle(self.runtime)

        # Assert
        self.assertEqual(log, f"brigade tick: node is not found at {self.gone}: the PATH is used in its place\n")

    def test_should_register_nothing_and_say_at_each_tick_that_the_path_is_not_found(self):
        # Arrange
        self.settle(self.runtime)

        # Act
        log = self.settle(self.later)

        # Assert
        self.assertEqual(log, f"brigade tick: node is not found at {self.gone}: the PATH is used in its place\n")
        self.assertIn(self.gone, self.configuration.read_text(encoding="utf-8"))

    def test_should_record_no_other_signal_at_a_later_tick(self):
        # Arrange
        self.settle(self.runtime)

        # Act
        self.settle(self.later)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(signal.count, 1)

    def test_should_record_a_signal_of_its_own_for_another_path_gone_of_the_same_tool(self):
        # Arrange
        self.settle(self.runtime)
        self.configuration.write_text('[tools]\nnode = "/nonexistent/node"\n', encoding="utf-8")

        # Act
        self.settle(self.later)

        # Assert
        first, second = self.read_signals()
        self.assertEqual(first.status, "dismissed")
        self.assertEqual(second.status, "new")
        self.assertEqual(second.fingerprint, "tool_gone:node:2026-10-19T09:05:00Z")

    def test_should_dismiss_the_signal_once_the_tool_is_found_again_registered_elsewhere_or_removed(self):
        # Arrange
        found_elsewhere = create_executable(self.root / "opt" / "node")
        rows = [
            ("found again", f'[tools]\nnode = "{self.gone}"\n', self.gone),
            ("registered elsewhere", f'[tools]\nnode = "{found_elsewhere}"\n', None),
            ("removed", "[tools]\n", None),
        ]
        for case, configuration, restored in rows:
            with self.subTest(case=case):
                self.configuration.write_text(f'[tools]\nnode = "{self.gone}"\n', encoding="utf-8")
                Path(self.gone).unlink(missing_ok=True)
                self.settle(self.runtime)
                self.configuration.write_text(configuration, encoding="utf-8")
                if restored is not None:
                    self.install("v1")

                # Act
                self.settle(self.later)

                # Assert
                self.assertEqual(self.read_signals()[0].status, "dismissed")

    def test_should_dismiss_nothing_twice_once_the_user_dismissed_the_signal(self):
        # Arrange
        self.settle(self.runtime)
        dismissed_by_the_user = {
            "schema_version": 1,
            "ts": "2026-10-19T09:01:00Z",
            "event": "dismissed",
            "fingerprint": "tool_gone:node:2026-10-19T09:00:00Z",
        }
        lines = self.paths.state_root / "inbox" / "signals.jsonl"
        lines.write_text(f"{lines.read_text()}{json.dumps(dismissed_by_the_user)}\n", encoding="utf-8")
        self.configuration.write_text("[tools]\n", encoding="utf-8")

        # Act
        self.settle(self.later)

        # Assert
        self.assertEqual(len(lines.read_text().splitlines()), 2)

    def test_should_wake_a_sleeping_tick_when_a_tool_goes(self):
        # Arrange
        write_json_atomically(self.paths.sleep_record_file, ASLEEP.to_document())

        # Act
        self.settle(self.runtime)

        # Assert
        self.assertIsNone(read_sleep_record(self.paths.sleep_record_file).sleep)
        self.assertEqual(read_ledger(self.paths.state_root).entries[-1].event, TickWoken(cause="tool", detail="node"))

    def test_should_let_the_tick_sleep_while_the_same_tool_stays_gone(self):
        # Arrange
        self.settle(self.runtime)
        write_json_atomically(self.paths.sleep_record_file, ASLEEP.to_document())

        # Act
        self.settle(self.later)

        # Assert
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file), ASLEEP)


class SettleARegisteredToolGoneWithOneCandidateTest(SettleRegisteredToolsTestCase):
    def setUp(self):
        super().setUp()
        self.installed = self.install("v2")

    def test_should_register_the_candidate_and_name_both_paths_in_the_log(self):
        # Act
        log = self.settle(self.runtime)

        # Assert
        self.assertEqual(self.configuration.read_text(encoding="utf-8"), f'[tools]\nnode = "{self.installed}"\n')
        self.assertEqual(
            log,
            f"brigade tick: node is gone from {self.gone}: registered at {self.installed}\n"
            f"brigade tick: node is {self.installed}, which overrides nothing on the PATH\n",
        )

    def test_should_record_one_signal_saying_so_over_two_ticks(self):
        # Arrange
        self.settle(self.runtime)

        # Act
        self.settle(self.later)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(signal.kind, "tool_replaced")
        self.assertEqual(signal.count, 1)
        self.assertEqual(signal.status, "new")
        self.assertEqual(
            signal.evidence,
            {
                "registered_tool": {
                    "name": "node",
                    "path": self.gone,
                    "replaced_by": self.installed,
                    "command": None,
                    "candidates": [],
                }
            },
        )

    def test_should_ask_when_the_line_of_the_configuration_cannot_be_changed(self):
        # Arrange
        self.configuration.write_text(f'tools = {{ node = "{self.gone}" }}\n', encoding="utf-8")

        # Act
        self.settle(self.runtime)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(signal.kind, "tool_gone")
        self.assertEqual(
            signal.evidence["registered_tool"]["candidates"],
            [{"path": self.installed, "command": f"brigade tool add node {self.installed}"}],
        )


class SettleARegisteredToolGoneWithSeveralCandidatesTest(SettleRegisteredToolsTestCase):
    def setUp(self):
        super().setUp()
        self.second = self.install("v2")
        self.third = self.install("v3")

    def test_should_ask_which_one_replaces_it_and_register_none(self):
        # Act
        log = self.settle(self.runtime)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(
            signal.evidence["registered_tool"]["candidates"],
            [
                {"path": self.second, "command": f"brigade tool add node {self.second}"},
                {"path": self.third, "command": f"brigade tool add node {self.third}"},
            ],
        )
        self.assertEqual(self.configuration.read_text(encoding="utf-8"), f'[tools]\nnode = "{self.gone}"\n')
        self.assertEqual(
            log,
            f"brigade tick: node is gone from {self.gone}, which one replaces it? brigade tool add node {self.second}"
            f" · brigade tool add node {self.third}\n"
            f"brigade tick: node is not found at {self.gone}: the PATH is used in its place\n",
        )

    def test_should_ask_the_question_once(self):
        # Arrange
        self.settle(self.runtime)

        # Act
        log = self.settle(self.later)

        # Assert
        self.assertNotIn("which one replaces it?", log)
        self.assertEqual(self.read_signals()[0].count, 1)

    def test_should_name_a_candidate_installed_since_in_the_same_signal(self):
        # Arrange
        self.settle(self.runtime)
        fourth = self.install("v4")

        # Act
        self.settle(self.later)

        # Assert
        (signal,) = self.read_signals()
        self.assertEqual(
            signal.evidence["registered_tool"]["candidates"][2],
            {"path": fourth, "command": f"brigade tool add node {fourth}"},
        )

    def test_should_register_the_only_candidate_left_and_dismiss_the_question(self):
        # Arrange
        self.settle(self.runtime)
        Path(self.third).unlink()

        # Act
        self.settle(self.later)

        # Assert
        question, replaced = self.read_signals()
        self.assertEqual(question.status, "dismissed")
        self.assertEqual(replaced.kind, "tool_replaced")
        self.assertEqual(replaced.status, "new")
