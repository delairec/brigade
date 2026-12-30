import unittest

from brigade.ledger.tick_action_unplanned import TickActionUnplanned

DOCUMENT = {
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
    "failures": 3,
}


class TickActionUnplannedTest(unittest.TestCase):
    def test_should_read_an_action_planned_no_more(self):
        # Act
        event = TickActionUnplanned.from_document({"event": "tick.action_unplanned", **DOCUMENT})

        # Assert
        self.assertEqual(
            event,
            TickActionUnplanned(
                action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main", failures=3
            ),
        )

    def test_should_write_an_action_planned_no_more(self):
        # Arrange
        event = TickActionUnplanned(
            action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main", failures=3
        )

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(document, DOCUMENT)
