import unittest
from datetime import UTC, datetime

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.place_profiles import place_profiles
from brigade.ledger.run_profiled import RunProfiled
from tests.unit.ledger.create_run_finished import create_run_finished

APPENDED = datetime(2026, 12, 28, 9, tzinfo=UTC)


def create_profile(run: str, finished_at: str | None) -> RunProfiled:
    return RunProfiled(run=run, segment=1, reading="nothing", families={}, checks=(), finished_at=finished_at)


class PlaceProfilesTest(unittest.TestCase):
    def test_should_place_a_profile_at_the_instant_its_segment_finished(self):
        # Arrange
        entries = (
            LedgerEntry(instant=APPENDED, event=create_profile("r2", "2026-11-20T12:00:00Z")),
            LedgerEntry(instant=APPENDED, event=create_run_finished("r3", segment=1)),
            LedgerEntry(instant=APPENDED, event=create_profile("r1", "2026-11-20T10:00:00Z")),
        )

        # Act
        placed = place_profiles(entries)

        # Assert
        self.assertEqual(
            placed,
            (
                LedgerEntry(
                    instant=datetime(2026, 11, 20, 12, tzinfo=UTC), event=create_profile("r2", "2026-11-20T12:00:00Z")
                ),
                LedgerEntry(
                    instant=datetime(2026, 11, 20, 10, tzinfo=UTC), event=create_profile("r1", "2026-11-20T10:00:00Z")
                ),
            ),
        )

    def test_should_place_nowhere_a_profile_that_does_not_know_when_its_segment_finished(self):
        # Arrange
        entries = (LedgerEntry(instant=APPENDED, event=create_profile("r1", None)),)

        # Act
        placed = place_profiles(entries)

        # Assert
        self.assertEqual(placed, ())
