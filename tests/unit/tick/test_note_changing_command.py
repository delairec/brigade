import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.tick_woken import TickWoken
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.note_changing_command import note_changing_command
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import Sleep, SleepRecord
from tests.unit.create_test_paths import create_test_paths
from tests.unit.list_recorded_events import list_recorded_events

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)


class NoteChangingCommandTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def test_should_wake_a_tick_asleep_naming_the_command(self):
        # Arrange
        asleep = SleepRecord(sleep=Sleep(since="2026-12-28T10:00:00Z", count=3, reason="nothing_left"))
        write_json_atomically(self.paths.sleep_record_file, asleep.to_document())

        # Act
        note_changing_command(self.paths, NOW, "request new")

        # Assert
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file).sleep, None)
        self.assertEqual(
            list_recorded_events(self.paths.state_root), [TickWoken(cause="command", detail="brigade request new")]
        )

    def test_should_tell_the_tick_at_work_that_a_command_changed_something(self):
        # Arrange
        write_json_atomically(self.paths.sleep_record_file, SleepRecord(commands_run=4, ticks_at_rest=2).to_document())

        # Act
        note_changing_command(self.paths, NOW, "request new")

        # Assert
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file), SleepRecord(commands_run=5, ticks_at_rest=2))

    def test_should_write_nothing_on_a_machine_no_tick_ran_on(self):
        # Act
        note_changing_command(self.paths, NOW, "init")

        # Assert
        self.assertEqual(self.paths.state_root.exists(), False)
