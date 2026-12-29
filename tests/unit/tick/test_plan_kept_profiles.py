import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.run_profiled import RunProfiled
from brigade.tick.actions import ProfileKeptSegment
from brigade.tick.plan_kept_profiles import plan_kept_profiles
from tests.unit.ledger.create_run_finished import create_run_finished

INSTANT = datetime(2026, 12, 28, 9, tzinfo=UTC)


class PlanKeptProfilesTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.runs = Path(root.name) / "runs"

    def keep_segment(self, run: str, segment: int) -> Path:
        directory = self.runs / run / "segments" / str(segment)
        directory.mkdir(parents=True)
        return directory

    def test_should_profile_each_kept_segment_that_finished_and_that_the_ledger_holds_no_profile_for(self):
        # Arrange
        (self.keep_segment("r1", 1) / "result.json").write_text("{}")
        (self.keep_segment("r1", 10) / "result.json").write_text("{}")
        (self.keep_segment("r1", 2) / "result.json").write_text("{}")
        (self.keep_segment("r2", 1) / "stdout.log").write_text("still running")
        entries = (
            LedgerEntry(instant=INSTANT, event=create_run_finished("r1", segment=2)),
            LedgerEntry(instant=INSTANT, event=RunProfiled(run="r1", segment=1, reading="cut", families={}, checks=())),
        )

        # Act
        actions = plan_kept_profiles(self.runs, lambda: entries)

        # Assert
        self.assertEqual(actions, (ProfileKeptSegment(run="r1", segment=2), ProfileKeptSegment(run="r1", segment=10)))

    def test_should_leave_to_its_own_run_a_segment_that_ends_while_the_ledger_is_read(self):
        # Arrange
        directory = self.keep_segment("r1", 1)

        def read_entries_while_the_segment_ends() -> tuple[LedgerEntry, ...]:
            (directory / "result.json").write_text("{}")
            return ()

        # Act
        actions = plan_kept_profiles(self.runs, read_entries_while_the_segment_ends)

        # Assert
        self.assertEqual(actions, ())

    def test_should_profile_nothing_on_a_machine_that_ran_nothing(self):
        # Act
        actions = plan_kept_profiles(self.runs, lambda: ())

        # Assert
        self.assertEqual(actions, ())
