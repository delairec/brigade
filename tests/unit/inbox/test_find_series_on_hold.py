import unittest
from datetime import UTC, datetime

from brigade.inbox.find_series_on_hold import find_series_on_hold
from brigade.ledger.action_series import ActionSeries
from brigade.ledger.ledger_entry import LedgerEntry
from tests.unit.tick.fail_launch import LAUNCH_OF_S3, create_failure

NINE = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
FAILURE = LedgerEntry(instant=NINE, event=create_failure())
FINGERPRINT_AT_NINE = "action_on_hold:LaunchTask:project=shop:wave=shop_w1:task=S3:branch=main:2026-10-19T09:00:00Z"
FINGERPRINT_AT_EIGHT = "action_on_hold:LaunchTask:project=shop:wave=shop_w1:task=S3:branch=main:2026-10-19T08:00:00Z"


class FindSeriesOnHoldTest(unittest.TestCase):
    def test_should_find_the_failures_of_the_hold_the_fingerprint_names_alone(self):
        # Arrange
        on_hold = ActionSeries(
            acted=LAUNCH_OF_S3, project="shop", error="fatal: already exists", failures=3, first=NINE, last=NINE
        )
        rows = [
            ("the hold", (FAILURE, FAILURE, FAILURE), FINGERPRINT_AT_NINE, on_hold),
            ("an earlier hold", (FAILURE, FAILURE, FAILURE), FINGERPRINT_AT_EIGHT, None),
            ("on hold no more", (FAILURE,), FINGERPRINT_AT_NINE, None),
        ]
        for case, entries, fingerprint, expected in rows:
            with self.subTest(case):
                # Act
                series = find_series_on_hold(entries, fingerprint)

                # Assert
                self.assertEqual(series, expected)
