import unittest

from brigade.ledger.tick_watch_failed import TickWatchFailed


class TickWatchFailedTest(unittest.TestCase):
    def test_should_read_the_failure_of_the_watch(self):
        # Arrange
        document = {"event": "tick.watch_failed", "project": "oak", "error": "git ls-remote exited 128"}

        # Act
        event = TickWatchFailed.from_document(document)

        # Assert
        self.assertEqual(event, TickWatchFailed(project="oak", error="git ls-remote exited 128"))

    def test_should_write_the_failure_of_the_watch(self):
        # Arrange
        event = TickWatchFailed(project="oak", error="git ls-remote exited 128")

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(document, {"project": "oak", "error": "git ls-remote exited 128"})
