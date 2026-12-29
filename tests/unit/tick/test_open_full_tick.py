import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.append_event import append_event
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.system.parse_configuration import Configuration
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.open_full_tick import TickOpening, open_full_tick
from brigade.tick.sleep_record import SleepRecord
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime


class OpenFullTickTest(unittest.TestCase):
    def test_should_read_the_configuration_its_digest_and_the_commands_and_the_facts_recorded_so_far(self):
        # Arrange
        paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        paths.configuration_file.parent.mkdir(parents=True)
        paths.configuration_file.write_bytes(b"stall_after = 60\n")
        write_json_atomically(paths.sleep_record_file, SleepRecord(commands_run=4).to_document())
        append_event(paths, datetime(2026, 12, 28, 11, 0, tzinfo=UTC), NoticeDismissed(notice="n1"))

        # Act
        opening = open_full_tick(create_test_runtime(paths), lambda: Configuration(stall_after=60))

        # Assert
        self.assertEqual(
            opening,
            TickOpening(
                configuration=Configuration(stall_after=60),
                configuration_digest="4a3f489a0aa5ec338393282e42ae580881e25da1415bffb06eaa270edc74503b",
                commands_run=4,
                known_entries=1,
            ),
        )
