import unittest
from datetime import UTC, datetime

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_pr_opened import MilestonePrOpened
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_started import WaveStarted
from brigade.tick.build_snapshot import MilestoneFacts, Snapshot, WaveFacts
from brigade.tick.holds_unread_work import holds_unread_work

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
STARTED = LedgerEntry(
    instant=NOW,
    event=WaveStarted.from_document(
        {"wave": "shop_w1", "project": "shop", "branch": None, "tasks": ["S3"], "login": None}
    ),
)
OPENED = LedgerEntry(instant=NOW, event=MilestonePrOpened(project="shop", milestone="M4", pr=7, login="shop-cli"))
CLOSED = LedgerEntry(instant=NOW, event=MilestoneClosed(project="shop", milestone="M4", pr=7))
ENDED = LedgerEntry(instant=NOW, event=WaveClosed(wave="shop_w1"))
NOTHING_READ = Snapshot(now=NOW)
WAVE_READ = Snapshot(now=NOW, waves=(WaveFacts(project="shop", wave="shop_w1"),))
MILESTONE_READ = Snapshot(
    now=NOW, milestones=(MilestoneFacts(project="shop", milestone="M4", branch="integration/tides"),)
)
SHOP = frozenset({"shop"})
NO_PROJECT = frozenset()


class HoldsUnreadWorkTest(unittest.TestCase):
    def test_should_find_the_open_work_the_tick_could_not_read(self):
        # Arrange
        rows = [
            ("a wave skipped", (STARTED,), SHOP, NOTHING_READ, True),
            ("a wave read", (STARTED,), SHOP, WAVE_READ, False),
            ("a wave of a project no longer registered", (STARTED,), NO_PROJECT, NOTHING_READ, False),
            ("a closed wave", (STARTED, ENDED), SHOP, NOTHING_READ, False),
            ("a milestone of a project no longer registered", (OPENED,), NO_PROJECT, NOTHING_READ, False),
            ("a pull request of a milestone skipped", (OPENED,), SHOP, NOTHING_READ, True),
            ("a pull request of a milestone read", (OPENED,), SHOP, MILESTONE_READ, False),
            ("a closed milestone", (OPENED, CLOSED), SHOP, NOTHING_READ, False),
        ]
        for name, entries, projects, snapshot, expected in rows:
            with self.subTest(name):
                # Act
                found = holds_unread_work(entries, projects, snapshot)

                # Assert
                self.assertEqual(found, expected)
