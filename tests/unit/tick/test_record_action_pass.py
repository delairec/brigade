import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.tick_action_passed import TickActionPassed
from brigade.tick.record_action_failure import record_action_failure
from brigade.tick.record_action_pass import record_action_pass
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events
from tests.unit.list_signal_statuses import list_signal_statuses
from tests.unit.tick.fail_launch import LAUNCH_OF_S3, create_failure, fail_launch

NOW = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
EARLIER = datetime(2026, 10, 19, 8, 50, tzinfo=UTC)


class RecordActionPassTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths, now=NOW)

    def test_should_record_nothing_for_an_action_that_had_not_failed(self):
        # Act
        record_action_pass(self.runtime, LAUNCH_OF_S3)

        # Assert
        self.assertEqual(list_recorded_events(self.paths.state_root), [])

    def test_should_record_the_pass_with_the_number_of_failures_it_ends(self):
        # Arrange
        fail_launch(self.paths, EARLIER)

        # Act
        record_action_pass(self.runtime, LAUNCH_OF_S3)

        # Assert
        self.assertEqual(
            list_recorded_events(self.paths.state_root)[1:],
            [TickActionPassed(**LAUNCH_OF_S3.to_document(), failures=1)],
        )

    def test_should_dismiss_the_signal_of_the_hold_it_ends_and_no_other(self):
        # Arrange
        note = NewSignal(kind="note", project="shop", fingerprint="note:474fa40ae4db", evidence={"text": "fix"})
        record_signal(self.paths, EARLIER, note)
        fail_launch(self.paths, EARLIER, EARLIER)
        record_action_failure(self.runtime, create_failure())

        # Act
        record_action_pass(self.runtime, LAUNCH_OF_S3)

        # Assert
        self.assertEqual(list_signal_statuses(self.paths.state_root, NOW), ["note new", "action_on_hold dismissed"])
