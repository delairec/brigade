import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.tick.record_action_failure import record_action_failure
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_signal_statuses import list_signal_statuses
from tests.unit.tick.fail_launch import create_failure, fail_launch

NOW = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
FIRST = datetime(2026, 10, 19, 8, 50, tzinfo=UTC)
SECOND = datetime(2026, 10, 19, 8, 55, tzinfo=UTC)
FINGERPRINT = "action_on_hold:LaunchTask:project=shop:wave=shop_w1:task=S3:branch=main:2026-10-19T08:50:00Z"


class RecordActionFailureTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths, now=NOW)

    def _read_signals(self) -> tuple[Signal, ...]:
        return read_inbox(self.paths.state_root, NOW)

    def test_should_record_no_signal_at_the_first_nor_at_the_second_failure_in_a_row(self):
        for failure in ("first", "second"):
            with self.subTest(failure):
                # Act
                record_action_failure(self.runtime, create_failure())

                # Assert
                self.assertEqual(self._read_signals(), ())

    def test_should_record_at_the_third_failure_in_a_row_the_signal_that_tells_the_hold(self):
        # Arrange
        fail_launch(self.paths, FIRST, SECOND)

        # Act
        record_action_failure(self.runtime, create_failure(error="fatal: already exists"))

        # Assert
        (signal,) = self._read_signals()
        self.assertEqual(signal.kind, "action_on_hold")
        self.assertEqual(signal.project, "shop")
        self.assertEqual(signal.fingerprint, FINGERPRINT)
        self.assertEqual(signal.status, "new")
        self.assertEqual(
            signal.evidence,
            {
                "action": "LaunchTask",
                "project": "shop",
                "wave": "shop_w1",
                "task": "S3",
                "milestone": None,
                "branch": "main",
                "order": None,
                "study": None,
                "worktree": None,
                "run": None,
                "segment": None,
                "error": "fatal: already exists",
                "failures": 3,
                "first_failure": "2026-10-19T08:50:00Z",
                "next_retry": "2026-10-19T10:00:00Z",
                "retry": f"brigade inbox retry {signal.id[:7]}",
            },
        )

    def test_should_record_the_same_signal_again_at_a_retry_that_fails(self):
        # Arrange
        fail_launch(self.paths, FIRST, SECOND)
        record_action_failure(self.runtime, create_failure())

        # Act
        record_action_failure(self.runtime, create_failure())

        # Assert
        (signal,) = self._read_signals()
        self.assertEqual(signal.count, 2)
        self.assertEqual(signal.evidence["failures"], 4)

    def test_should_dismiss_the_signal_at_another_error(self):
        # Arrange
        fail_launch(self.paths, FIRST, SECOND)
        record_action_failure(self.runtime, create_failure())

        # Act
        record_action_failure(self.runtime, create_failure(error="no space left"))

        # Assert
        (signal,) = self._read_signals()
        self.assertEqual(signal.count, 1)
        self.assertEqual(signal.status, "dismissed")

    def test_should_tell_a_second_hold_of_the_action_by_another_signal(self):
        # Arrange
        fail_launch(self.paths, FIRST, SECOND)
        record_action_failure(self.runtime, create_failure())
        record_action_failure(self.runtime, create_failure(error="no space left"))
        record_action_failure(self.runtime, create_failure(error="no space left"))

        # Act
        record_action_failure(self.runtime, create_failure(error="no space left"))

        # Assert
        self.assertEqual(
            list_signal_statuses(self.paths.state_root, NOW), ["action_on_hold dismissed", "action_on_hold new"]
        )

    def test_should_dismiss_no_signal_the_user_dismissed(self):
        # Arrange
        fail_launch(self.paths, FIRST, SECOND)
        record_action_failure(self.runtime, create_failure())
        dismiss_signal(self.paths, NOW, self._read_signals()[0])
        signals = self.paths.state_root / "inbox" / "signals.jsonl"
        written = signals.read_text(encoding="utf-8")

        # Act
        record_action_failure(self.runtime, create_failure(error="no space left"))

        # Assert
        self.assertEqual(signals.read_text(encoding="utf-8"), written)
