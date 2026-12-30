import unittest
from datetime import UTC, datetime

from brigade.inbox.fingerprint_action_on_hold import fingerprint_action_on_hold
from brigade.ledger.action_series import ActionSeries
from brigade.ledger.tick_action import TickAction


class FingerprintActionOnHoldTest(unittest.TestCase):
    def test_should_name_the_action_what_it_acts_on_and_the_instant_of_its_first_failure(self):
        # Arrange
        series = ActionSeries(
            acted=TickAction(action="LaunchTask", project="shop", wave="shop_w1", task="S3"),
            project="shop",
            error="no answer",
            failures=4,
            first=datetime(2026, 10, 19, 9, 0, tzinfo=UTC),
            last=datetime(2026, 10, 19, 10, 5, tzinfo=UTC),
        )

        # Act
        fingerprint = fingerprint_action_on_hold(series)

        # Assert
        self.assertEqual(
            fingerprint, "action_on_hold:LaunchTask:project=shop:wave=shop_w1:task=S3:2026-10-19T09:00:00Z"
        )
