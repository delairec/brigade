import dataclasses
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.tick_woken import TickWoken
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import Sleep, SleepRecord
from brigade.tick.wake_tick import wake_tick
from tests.unit.create_test_paths import create_test_paths
from tests.unit.list_recorded_events import list_recorded_events

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
ASLEEP = SleepRecord(
    sleep=Sleep(since="2026-12-28T10:00:00Z", count=3, reason="nothing_left"),
    ticks_with_nothing_left=3,
    ticks_at_rest=3,
    last_full_tick="2026-12-28T10:00:00Z",
)


class WakeTickTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def test_should_wake_the_tick_start_both_counts_again_and_record_the_cause(self):
        # Arrange
        write_json_atomically(self.paths.sleep_record_file, ASLEEP.to_document())

        # Act
        woken = wake_tick(self.paths, NOW, TickWoken(cause="ref", detail="main of oak"))

        # Assert
        self.assertEqual(woken, True)
        self.assertEqual(
            read_sleep_record(self.paths.sleep_record_file),
            SleepRecord(woken_at="2026-12-28T11:00:00Z", last_full_tick="2026-12-28T10:00:00Z"),
        )
        self.assertEqual(list_recorded_events(self.paths.state_root), [TickWoken(cause="ref", detail="main of oak")])

    def test_should_let_the_tick_sleep_at_its_next_rest_when_the_day_or_a_due_time_wakes_it(self):
        for cause, expected in [
            ("day", True),
            ("due_time", True),
            ("ref", False),
            ("config.toml", False),
            ("command", False),
            ("hand", False),
        ]:
            with self.subTest(cause=cause):
                # Arrange
                write_json_atomically(self.paths.sleep_record_file, ASLEEP.to_document())

                # Act
                wake_tick(self.paths, NOW, TickWoken(cause=cause, detail=None))

                # Assert
                self.assertEqual(read_sleep_record(self.paths.sleep_record_file).sleeps_at_next_rest, expected)

    def test_should_change_nothing_on_a_tick_already_awake(self):
        # Arrange
        awake = dataclasses.replace(ASLEEP, sleep=None, ticks_at_rest=2)
        write_json_atomically(self.paths.sleep_record_file, awake.to_document())

        # Act
        woken = wake_tick(self.paths, NOW, TickWoken(cause="hand", detail=None))

        # Assert
        self.assertEqual(woken, False)
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file), awake)
        self.assertEqual(list_recorded_events(self.paths.state_root), [])
