import dataclasses
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from brigade.commands.scheduler_wake import COMMAND
from brigade.ledger.tick_woken import TickWoken
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import Sleep, SleepRecord
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events

AWAKE = SleepRecord(ticks_at_rest=2)
ASLEEP = dataclasses.replace(AWAKE, sleep=Sleep(since="2026-10-19T08:00:00Z", count=3, reason="nothing_left"))


class SchedulerWakeTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths)

    def test_should_wake_a_sleeping_tick_by_hand(self):
        # Arrange
        write_json_atomically(self.paths.sleep_record_file, ASLEEP.to_document())

        # Act
        document = COMMAND.run(Namespace(), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "woken": True})
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file).sleep, None)
        self.assertEqual(list_recorded_events(self.paths.state_root), [TickWoken(cause="hand", detail=None)])

    def test_should_change_nothing_on_an_awake_tick(self):
        # Arrange
        write_json_atomically(self.paths.sleep_record_file, AWAKE.to_document())

        # Act
        document = COMMAND.run(Namespace(), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "woken": False})
        self.assertEqual(read_sleep_record(self.paths.sleep_record_file), SleepRecord(ticks_at_rest=2))
        self.assertEqual(list_recorded_events(self.paths.state_root), [])

    def test_should_say_when_the_full_tick_runs_or_that_the_tick_was_awake(self):
        # Arrange
        rows = [
            (True, "the tick is awake: a full tick runs at the next firing, five minutes at the latest"),
            (False, "the tick is awake already: nothing changed"),
        ]
        for woken, expected in rows:
            with self.subTest(woken=woken):
                # Act
                text = COMMAND.render_text({"schema_version": 1, "woken": woken})

                # Assert
                self.assertEqual(text, expected)
