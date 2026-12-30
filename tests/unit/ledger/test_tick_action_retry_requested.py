import unittest

from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested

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
}


class TickActionRetryRequestedTest(unittest.TestCase):
    def test_should_read_the_request_for_a_retry(self):
        # Act
        event = TickActionRetryRequested.from_document({"event": "tick.action_retry_requested", **DOCUMENT})

        # Assert
        self.assertEqual(
            event,
            TickActionRetryRequested(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main"),
        )

    def test_should_write_the_request_for_a_retry(self):
        # Arrange
        event = TickActionRetryRequested(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main")

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(document, DOCUMENT)
