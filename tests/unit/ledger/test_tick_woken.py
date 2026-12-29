import unittest

from brigade.ledger.tick_woken import TickWoken


class TickWokenTest(unittest.TestCase):
    def test_should_read_the_wake_of_the_tick(self):
        # Arrange
        document = {"event": "tick.woken", "cause": "ref", "detail": "main of oak"}

        # Act
        event = TickWoken.from_document(document)

        # Assert
        self.assertEqual(event, TickWoken(cause="ref", detail="main of oak"))

    def test_should_write_the_wake_of_the_tick(self):
        # Arrange
        event = TickWoken(cause="ref", detail="main of oak")

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(document, {"cause": "ref", "detail": "main of oak"})
