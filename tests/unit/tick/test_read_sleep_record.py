import json
import tempfile
import unittest
from pathlib import Path

from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import SleepRecord


class ReadSleepRecordTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "sleep.json"

    def test_should_read_an_awake_tick_from_no_file(self):
        # Act
        record = read_sleep_record(self.path)

        # Assert
        self.assertEqual(record, SleepRecord())

    def test_should_read_an_awake_tick_from_a_file_it_cannot_read(self):
        # Arrange
        for content in ("{", "[]", '{"schema_version": 1}'):
            with self.subTest(content=content):
                # Arrange
                self.path.write_text(content, encoding="utf-8")

                # Act
                record = read_sleep_record(self.path)

                # Assert
                self.assertEqual(record, SleepRecord())

    def test_should_read_the_record_the_last_tick_wrote(self):
        # Arrange
        self.path.write_text(json.dumps(SleepRecord(ticks_at_rest=4).to_document()), encoding="utf-8")

        # Act
        record = read_sleep_record(self.path)

        # Assert
        self.assertEqual(record, SleepRecord(ticks_at_rest=4))
