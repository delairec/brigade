import dataclasses
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.tick_watch_failed import TickWatchFailed
from brigade.tick.note_watch_failures import note_watch_failures
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import WatchFailure
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events

FIRST_FIRING = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
SECOND_FIRING = datetime(2026, 12, 28, 11, 5, tzinfo=UTC)
NO_FAILURE = {}


class NoteWatchFailuresTest(unittest.TestCase):
    def setUp(self):
        self.runtime = create_test_runtime(
            create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory()))), now=FIRST_FIRING
        )
        self.later = dataclasses.replace(self.runtime, now=SECOND_FIRING)

    def _read_failures(self) -> dict[str, WatchFailure]:
        return read_sleep_record(self.runtime.paths.sleep_record_file).watch_failures

    def test_should_record_once_the_failure_of_a_project_over_two_firings(self):
        # Arrange
        note_watch_failures(self.runtime, {"oak": "no route to host"})

        # Act
        note_watch_failures(self.later, {"oak": "no route to host"})

        # Assert
        self.assertEqual(
            self._read_failures(), {"oak": WatchFailure(error="no route to host", since="2026-12-28T11:00:00Z")}
        )
        self.assertEqual(
            list_recorded_events(self.runtime.paths.state_root),
            [TickWatchFailed(project="oak", error="no route to host")],
        )

    def test_should_forget_the_failure_of_a_project_read_again(self):
        # Arrange
        note_watch_failures(self.runtime, {"oak": "no route to host"})

        # Act
        note_watch_failures(self.later, NO_FAILURE)

        # Assert
        self.assertEqual(self._read_failures(), {})
