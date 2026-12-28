import unittest

from brigade.ledger.tick_slept import TickSlept


class TickSleptTest(unittest.TestCase):
    def test_should_read_the_sleep_of_the_tick(self):
        # Arrange
        document = {
            "event": "tick.slept",
            "count": 12,
            "reason": "user_alone",
            "awaits": ["the merge of pull request 7 of oak"],
        }

        # Act
        event = TickSlept.from_document(document)

        # Assert
        self.assertEqual(
            event, TickSlept(count=12, reason="user_alone", awaits=("the merge of pull request 7 of oak",))
        )

    def test_should_write_the_sleep_of_the_tick(self):
        # Arrange
        event = TickSlept(count=12, reason="user_alone", awaits=("the merge of pull request 7 of oak",))

        # Act
        document = event.to_document()

        # Assert
        self.assertEqual(
            document, {"count": 12, "reason": "user_alone", "awaits": ["the merge of pull request 7 of oak"]}
        )
