import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.action_series import ActionSeries
from brigade.tick.list_actions_on_hold import list_actions_on_hold
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.tick.fail_launch import LAUNCH_OF_S3, fail_launch


class ListActionsOnHoldTest(unittest.TestCase):
    def test_should_list_the_action_held_back_at_the_instant_of_the_tick(self):
        # Arrange
        paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        fail_launch(
            paths,
            datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
            datetime(2026, 10, 19, 8, 5, tzinfo=UTC),
            datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
        )
        on_hold_since_eight = ActionSeries(
            acted=LAUNCH_OF_S3,
            project="shop",
            error="fatal: already exists",
            failures=3,
            first=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
            last=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
        )
        for now, expected in [
            (datetime(2026, 10, 19, 9, 9, tzinfo=UTC), (on_hold_since_eight,)),
            (datetime(2026, 10, 19, 9, 10, tzinfo=UTC), ()),
        ]:
            with self.subTest(now=now):
                # Act
                on_hold = list_actions_on_hold(create_test_runtime(paths, now=now))

                # Assert
                self.assertEqual(on_hold, expected)
