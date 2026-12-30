import unittest

from brigade.ledger.tick_action_passed import TickActionPassed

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


class TickActionPassedTest(unittest.TestCase):
    def test_should_read_the_pass_of_an_action(self):
        # Act
        event = TickActionPassed.from_document({"event": "tick.action_passed", **DOCUMENT})

        # Assert
        self.assertEqual(
            event,
            TickActionPassed(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main", failures=3),
        )

    def test_should_write_the_pass_of_an_action(self):
        # Arrange
        event = TickActionPassed(
            action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main", failures=3
        )

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(document, DOCUMENT)
