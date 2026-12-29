import dataclasses
import tempfile
import unittest
from pathlib import Path

from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import SleepRecord
from brigade.tick.update_sleep_record import update_sleep_record
from tests.unit.create_test_paths import create_test_paths


class UpdateSleepRecordTest(unittest.TestCase):
    def test_should_change_the_record_as_it_stands_on_the_machine(self):
        # Arrange
        paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        update_sleep_record(paths, lambda record: dataclasses.replace(record, commands_run=1))

        # Act
        updated = update_sleep_record(paths, lambda record: dataclasses.replace(record, ticks_at_rest=5))

        # Assert
        self.assertEqual(updated, SleepRecord(commands_run=1, ticks_at_rest=5))
        self.assertEqual(read_sleep_record(paths.sleep_record_file), SleepRecord(commands_run=1, ticks_at_rest=5))
