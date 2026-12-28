import unittest
from datetime import UTC, datetime

from brigade.tick.count_rest import count_rest
from brigade.tick.rest import Rest
from brigade.tick.sleep_record import Awaited, Sleep, SleepRecord

NOW = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
MERGE = Awaited(act="the merge of pull request 7 of oak", project="oak", pull_request=7)
NOTHING_LEFT = Rest(state="nothing_left")
USER_ALONE = Rest(state="user_alone", awaits=(MERGE,))
KEPT_AWAKE = Rest(state="kept_awake")


class CountRestTest(unittest.TestCase):
    def test_should_stay_awake_at_the_second_tick_with_nothing_left(self):
        # Arrange
        record = SleepRecord(ticks_with_nothing_left=1, ticks_at_rest=1)

        # Act
        counted = count_rest(record, NOTHING_LEFT, NOW)

        # Assert
        self.assertEqual(counted, SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=2))

    def test_should_sleep_at_the_third_tick_with_nothing_left(self):
        # Arrange
        record = SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=5)

        # Act
        counted = count_rest(record, NOTHING_LEFT, NOW)

        # Assert
        self.assertEqual(counted.sleep, Sleep(since="2026-12-28T10:00:00Z", count=3, reason="nothing_left"))

    def test_should_stay_awake_at_the_eleventh_tick_awaiting_the_user_alone(self):
        # Arrange
        record = SleepRecord(ticks_at_rest=10)

        # Act
        counted = count_rest(record, USER_ALONE, NOW)

        # Assert
        self.assertEqual(counted, SleepRecord(ticks_at_rest=11))

    def test_should_sleep_at_the_twelfth_tick_awaiting_the_user_alone(self):
        # Arrange
        record = SleepRecord(ticks_at_rest=11)

        # Act
        counted = count_rest(record, USER_ALONE, NOW)

        # Assert
        self.assertEqual(
            counted.sleep, Sleep(since="2026-12-28T10:00:00Z", count=12, reason="user_alone", awaits=(MERGE,))
        )

    def test_should_start_the_count_of_nothing_left_again_at_a_tick_awaiting_the_user(self):
        # Arrange
        record = SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=2)

        # Act
        counted = count_rest(record, USER_ALONE, NOW)

        # Assert
        self.assertEqual(counted, SleepRecord(ticks_with_nothing_left=0, ticks_at_rest=3))

    def test_should_start_both_counts_again_at_a_tick_kept_awake(self):
        # Arrange
        record = SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=11)

        # Act
        counted = count_rest(record, KEPT_AWAKE, NOW)

        # Assert
        self.assertEqual(counted, SleepRecord(ticks_with_nothing_left=0, ticks_at_rest=0))

    def test_should_sleep_again_at_the_first_rest_after_a_wake_by_the_day(self):
        # Arrange
        record = SleepRecord(sleeps_at_next_rest=True)

        # Act
        counted = count_rest(record, NOTHING_LEFT, NOW)

        # Assert
        self.assertEqual(
            counted,
            SleepRecord(
                sleep=Sleep(since="2026-12-28T10:00:00Z", count=1, reason="nothing_left"),
                ticks_with_nothing_left=1,
                ticks_at_rest=1,
                sleeps_at_next_rest=False,
            ),
        )

    def test_should_keep_the_sleep_due_at_the_next_rest_over_a_tick_kept_awake(self):
        # Arrange
        record = SleepRecord(sleeps_at_next_rest=True)

        # Act
        counted = count_rest(record, KEPT_AWAKE, NOW)

        # Assert
        self.assertEqual(counted, SleepRecord(sleeps_at_next_rest=True))
