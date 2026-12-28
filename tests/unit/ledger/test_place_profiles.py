import unittest
from datetime import UTC, datetime

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.place_profiles import place_profiles
from brigade.ledger.run_profiled import RunProfiled
from tests.unit.ledger.create_run_finished import create_run_finished


def create_profile(run: str, segment: int) -> RunProfiled:
    return RunProfiled(run=run, segment=segment, reading="nothing", families={}, checks=())


class PlaceProfilesTest(unittest.TestCase):
    def test_should_place_a_profile_at_the_instant_its_segment_finished(self):
        # Arrange
        finished_first = datetime(2026, 11, 20, 10, tzinfo=UTC)
        finished_second = datetime(2026, 11, 20, 12, tzinfo=UTC)
        appended = datetime(2026, 12, 28, 9, tzinfo=UTC)
        entries = (
            LedgerEntry(instant=finished_first, event=create_run_finished("r1", segment=1)),
            LedgerEntry(instant=finished_second, event=create_run_finished("r1", segment=2)),
            LedgerEntry(instant=appended, event=create_profile("r1", 2)),
            LedgerEntry(instant=appended, event=create_profile("r1", 1)),
        )

        # Act
        placed = place_profiles(entries)

        # Assert
        self.assertEqual(
            placed,
            (
                LedgerEntry(instant=finished_second, event=create_profile("r1", 2)),
                LedgerEntry(instant=finished_first, event=create_profile("r1", 1)),
            ),
        )

    def test_should_place_nowhere_a_profile_whose_segment_the_ledger_does_not_show_finished(self):
        # Arrange
        appended = datetime(2026, 12, 28, 9, tzinfo=UTC)
        entries = (LedgerEntry(instant=appended, event=create_profile("r1", 1)),)

        # Act
        placed = place_profiles(entries)

        # Assert
        self.assertEqual(placed, ())
