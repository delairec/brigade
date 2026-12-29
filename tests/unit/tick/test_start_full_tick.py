import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import WatchFailure
from brigade.tick.start_full_tick import ForgeAccess, TickStart, start_full_tick
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.tick.create_registry_runtime import create_registry_paths, create_registry_runtime

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
REGISTRY = {
    "PROJECT": {
        "elm": (("PATH", "/srv/elm"), ("MAIN", "main"), ("FORGE", "github")),
        "oak": (("PATH", "/srv/oak"), ("MAIN", "trunk"), ("FORGE", "github")),
        "shop": (("PATH", "/srv/shop"), ("MAIN", "main"), ("FORGE", "none")),
    }
}


class StartFullTickTest(unittest.TestCase):
    def test_should_read_the_heads_of_the_projects_whose_login_answers_and_note_the_one_it_could_not_read(self):
        # Arrange
        paths = create_registry_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        runtime = create_registry_runtime(paths, REGISTRY, BranchReaderDouble({"/srv/shop": {"main": "0123abc"}}), NOW)

        # Act
        start = start_full_tick(
            runtime, ForgeAccess(read_environment=lambda project, key: {}, silenced_projects=frozenset({"elm"}))
        )

        # Assert
        self.assertEqual(
            start,
            TickStart(
                mains={"elm": "main", "oak": "trunk", "shop": "main"},
                heads={"shop": {"main": "0123abc"}},
            ),
        )
        self.assertEqual(
            read_sleep_record(paths.sleep_record_file).watch_failures,
            {"oak": WatchFailure(error="/srv/oak does not answer", since="2026-12-28T11:00:00Z")},
        )
