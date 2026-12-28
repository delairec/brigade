import unittest
from datetime import UTC, datetime

from brigade.tick.build_snapshot import MilestoneFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.list_followed_branches import list_followed_branches


class ListFollowedBranchesTest(unittest.TestCase):
    def test_should_name_the_branches_of_the_milestones_the_waves_and_the_tasks_of_the_project_alone(self):
        # Arrange
        snapshot = Snapshot(
            now=datetime(2026, 10, 6, 12, 0, tzinfo=UTC),
            milestones=(
                MilestoneFacts(project="shop", milestone="M4", branch="integration/tides"),
                MilestoneFacts(project="shop", milestone="M5", branch="integration/dunes"),
                MilestoneFacts(project="depot", milestone="M1", branch="integration/racks"),
            ),
            waves=(
                WaveFacts(
                    project="shop",
                    wave="shop_w1",
                    base="integration/tides",
                    tasks=(TaskFacts(name="S3", branch="feature/S3-task"),),
                ),
                WaveFacts(project="shop", wave="shop_w2", base="main"),
                WaveFacts(project="shop", wave="shop_w3"),
                WaveFacts(project="depot", wave="depot_w1", base="trunk"),
            ),
        )

        # Act
        followed = list_followed_branches(snapshot, "shop")

        # Assert
        self.assertEqual(followed, ("feature/S3-task", "integration/dunes", "integration/tides", "main"))
