import unittest

from brigade.profiles.measure_times import SegmentTimes, measure_times
from tests.unit.profiles.create_recorded_acts import create_act, create_record, create_turn


class MeasureTimesTest(unittest.TestCase):
    def test_should_read_each_gap_from_what_it_ends_on_and_after_a_finished_turn_as_idle(self):
        # Arrange
        record = create_record(
            turns=(
                create_turn("2026-11-20T10:00:00.000Z", "2026-11-20T10:00:02.000Z"),
                create_turn("2026-11-20T10:00:14.000Z", "2026-11-20T10:00:15.000Z", finished=True),
                create_turn("2026-11-20T10:01:15.000Z"),
            ),
            acts=(
                create_act("shell", answered_at="2026-11-20T10:00:05.000Z"),
                create_act("read", answered_at="2026-11-20T10:00:12.000Z"),
                create_act("text", turn=1),
            ),
        )

        # Act
        times = measure_times(record)

        # Assert
        self.assertEqual(
            times, SegmentTimes(model_ms=5000, tool_ms=10000, idle_ms=60000, tool_ms_by_act={0: 3000, 1: 7000})
        )

    def test_should_count_the_wait_for_the_first_message_when_the_client_recorded_the_start(self):
        # Arrange
        record = create_record(
            turns=(create_turn("2026-11-20T10:00:04+00:00"),), acts=(), started_at="2026-11-20T10:00:00+00:00"
        )

        # Act
        times = measure_times(record)

        # Assert
        self.assertEqual(times, SegmentTimes(model_ms=4000, tool_ms=0, idle_ms=0, tool_ms_by_act={}))

    def test_should_measure_no_time_when_the_client_recorded_no_instant(self):
        # Act
        times = measure_times(create_record(turns=(create_turn(),), acts=(create_act("text"),)))

        # Assert
        self.assertIsNone(times)
