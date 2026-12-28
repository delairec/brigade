import json
import subprocess
from unittest.mock import ANY

from tests.cli.temporary_machine import CLONE_ENTRY_POINT
from tests.cli.wave_tick_test_case import LaunchingTickTestCase

SLEEP_LINES = (
    r"asleep     since \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z, after 3 ticks with nothing left\n"
    r"wake       brigade scheduler wake\n"
)


class BrigadeTickAsleepTest(LaunchingTickTestCase):
    def setUp(self):
        super().setUp()
        (self.state / "ledger" / "2026-10.jsonl").unlink()
        self.register_on_github("main")
        self.run_tick("--once")
        self.run_tick("--once")
        self.run_tick("--once")

    def run_scheduler(self, *arguments: str) -> subprocess.CompletedProcess:
        return self.machine.run_brigade(
            CLONE_ENTRY_POINT, "scheduler", *arguments, environment=self.describe_environment()
        )

    def run_status(self, *options: str) -> subprocess.CompletedProcess:
        return self.machine.run_brigade(CLONE_ENTRY_POINT, "status", *options, environment=self.describe_environment())

    def wake_then_tick(self) -> subprocess.CompletedProcess:
        self.run_scheduler("wake")
        return self.run_tick("--once", "--json")

    def test_should_run_the_watch_alone_without_calling_the_forge_after_three_ticks_with_nothing_left(self):
        # Arrange
        self.gh_calls.write_text("")

        # Act
        firing = self.run_tick("--once", "--json")

        # Assert
        self.assertEqual(firing.returncode, 0, firing.stderr)
        self.assertEqual(json.loads(firing.stdout)["mode"], "watch")
        self.assertEqual(self.gh_calls.read_text(), "")

    def test_should_say_the_sleep_in_the_status_and_exit_0(self):
        # Act
        completed = self.run_status()

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, SLEEP_LINES)

    def test_should_say_the_sleep_in_the_scheduler_status_and_exit_0(self):
        # Act
        completed = self.run_scheduler("status")

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, SLEEP_LINES)

    def test_should_run_a_full_tick_at_the_next_firing_once_woken_by_hand(self):
        # Arrange
        self.gh_calls.write_text("")

        # Act
        firing = self.wake_then_tick()

        # Assert
        self.assertEqual(firing.returncode, 0, firing.stderr)
        self.assertEqual(json.loads(firing.stdout)["mode"], "once")
        self.assertIn("api graphql", self.gh_calls.read_text())
        self.assertEqual(
            self.read_events(),
            [
                {
                    "schema_version": 1,
                    "ts": ANY,
                    "event": "tick.slept",
                    "count": 3,
                    "reason": "nothing_left",
                    "awaits": [],
                },
                {"schema_version": 1, "ts": ANY, "event": "tick.woken", "cause": "hand", "detail": None},
            ],
        )
