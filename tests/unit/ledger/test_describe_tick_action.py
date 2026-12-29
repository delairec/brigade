import unittest

from brigade.ledger.describe_tick_action import describe_tick_action
from brigade.ledger.tick_action import TickAction


class DescribeTickActionTest(unittest.TestCase):
    def test_should_say_in_words_what_is_done_and_on_what(self):
        # Arrange
        launch = TickAction(action="LaunchTask", project="shop", wave="shop_w1", task="S3")

        # Act
        described = describe_tick_action(launch)

        # Assert
        self.assertEqual(described, "launch task on project shop, wave shop_w1, task S3")
