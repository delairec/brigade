import json
import tempfile
import unittest
from pathlib import Path

from brigade.tick.plan_launches import HeldTask
from brigade.tick.read_tasks_not_launched import read_tasks_not_launched
from brigade.tick.tasks_not_launched import TasksNotLaunched

READING = {
    "schema_version": 1,
    "ts": "2026-10-19T08:55:00Z",
    "tasks": [{"project": "oak", "wave": "oak_w2", "task": "B3", "cause": "after B2"}],
}


class ReadTasksNotLaunchedTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tasks-not-launched.json"

    def test_should_read_the_tasks_the_last_full_tick_did_not_launch_with_its_instant(self):
        # Arrange
        self.path.write_text(json.dumps(READING), encoding="utf-8")

        # Act
        reading = read_tasks_not_launched(self.path)

        # Assert
        self.assertEqual(
            reading,
            TasksNotLaunched(
                ts="2026-10-19T08:55:00Z",
                tasks=(HeldTask(project="oak", wave="oak_w2", task="B3", cause="after B2"),),
            ),
        )

    def test_should_hold_no_reading_before_the_first_full_tick(self):
        # Act
        reading = read_tasks_not_launched(self.path)

        # Assert
        self.assertIsNone(reading)

    def test_should_hold_no_reading_when_the_file_cannot_be_read(self):
        # Arrange
        rows = [
            ("cut short", b'{"schema_version": 1, "ts"'),
            ("not text", b"\xff\xfe"),
            ("of another schema", json.dumps({**READING, "schema_version": 2}).encode()),
            ("without its tasks", b'{"schema_version": 1, "ts": "2026-10-19T08:55:00Z"}'),
            ("a task without its cause", json.dumps({**READING, "tasks": [{"project": "oak"}]}).encode()),
            ("dated by no instant", json.dumps({**READING, "ts": "yesterday"}).encode()),
        ]
        for case, content in rows:
            with self.subTest(case=case):
                self.path.write_bytes(content)

                # Act
                reading = read_tasks_not_launched(self.path)

                # Assert
                self.assertIsNone(reading)
