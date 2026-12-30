import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.read_inbox import read_inbox
from brigade.ledger.append_event import append_event
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_unplanned import TickActionUnplanned
from brigade.tick.drop_unplanned_actions import drop_unplanned_actions
from brigade.tick.list_unplanned_actions import TickPlan
from brigade.tick.record_action_failure import record_action_failure
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events
from tests.unit.tick.fail_launch import LAUNCH_OF_S3, create_failure, fail_launch

NOW = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
EARLIER = datetime(2026, 10, 19, 8, 50, tzinfo=UTC)
NOTHING_PLANNED = frozenset()
NO_PROJECT_READ = frozenset()
SHOP_READ = frozenset({"shop"})


class DropUnplannedActionsTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths, now=NOW)

    def test_should_record_an_action_planned_no_more_and_dismiss_its_signal(self):
        # Arrange
        fail_launch(self.paths, EARLIER, EARLIER)
        record_action_failure(self.runtime, create_failure())

        # Act
        drop_unplanned_actions(self.runtime, TickPlan(planned=NOTHING_PLANNED, projects_read=SHOP_READ))

        # Assert
        self.assertIn(
            TickActionUnplanned(**LAUNCH_OF_S3.to_document(), failures=3), list_recorded_events(self.paths.state_root)
        )
        self.assertEqual(read_inbox(self.paths.state_root, NOW)[0].status, "dismissed")

    def test_should_leave_as_it_is_an_action_planned_or_of_a_project_not_read(self):
        # Arrange
        fail_launch(self.paths, EARLIER)
        for case, plan in [
            ("planned", TickPlan(planned=frozenset({LAUNCH_OF_S3}), projects_read=SHOP_READ)),
            ("of a project not read", TickPlan(planned=NOTHING_PLANNED, projects_read=NO_PROJECT_READ)),
        ]:
            with self.subTest(case):
                # Act
                drop_unplanned_actions(self.runtime, plan)

                # Assert
                self.assertEqual(list_recorded_events(self.paths.state_root), [create_failure()])

    def test_should_drop_the_run_of_a_study_no_project_holds(self):
        # Arrange
        launch = TickAction(action="LaunchStudy", study="health")
        append_event(self.paths, EARLIER, create_failure(launch))

        # Act
        drop_unplanned_actions(self.runtime, TickPlan(planned=NOTHING_PLANNED, projects_read=NO_PROJECT_READ))

        # Assert
        self.assertEqual(
            list_recorded_events(self.paths.state_root)[1:],
            [TickActionUnplanned(**launch.to_document(), failures=1)],
        )
