import unittest
from datetime import UTC, datetime

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.tick_action import TickAction

LAST = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
FIRST = datetime(2026, 10, 19, 8, 50, tzinfo=UTC)


def create_series(failures: int, *, retry_requested: bool = False) -> ActionSeries:
    return ActionSeries(
        acted=TickAction(action="LaunchStudy", study="health"),
        project=None,
        error="no answer",
        failures=failures,
        first=FIRST,
        last=LAST,
        retry_requested=retry_requested,
    )


class ActionSeriesTest(unittest.TestCase):
    def test_should_be_on_hold_from_the_third_failure_in_a_row(self):
        # Arrange
        for failures, expected in [(1, False), (2, False), (3, True), (4, True)]:
            with self.subTest(failures=failures):
                # Act
                on_hold = create_series(failures).is_on_hold

                # Assert
                self.assertEqual(on_hold, expected)

    def test_should_be_retried_an_hour_after_its_last_failure(self):
        # Act
        next_retry = create_series(3).next_retry

        # Assert
        self.assertEqual(next_retry, datetime(2026, 10, 19, 10, 0, tzinfo=UTC))

    def test_should_hold_an_action_back_within_the_hour_of_its_last_failure_alone(self):
        # Arrange
        for case, series, now, expected in [
            ("two failures", create_series(2), datetime(2026, 10, 19, 9, 5, tzinfo=UTC), False),
            ("at the failure", create_series(3), LAST, True),
            ("within the hour", create_series(3), datetime(2026, 10, 19, 9, 59, 59, tzinfo=UTC), True),
            ("an hour after", create_series(3), datetime(2026, 10, 19, 10, 0, tzinfo=UTC), False),
            ("on a request", create_series(3, retry_requested=True), datetime(2026, 10, 19, 9, 5, tzinfo=UTC), False),
            ("dated after the tick", create_series(3), datetime(2026, 10, 19, 8, 55, tzinfo=UTC), False),
        ]:
            with self.subTest(case):
                # Act
                held = series.holds_back(now)

                # Assert
                self.assertEqual(held, expected)
