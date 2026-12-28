import unittest
from datetime import UTC, datetime

from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.task_state import TaskState
from brigade.tick.holds_new_fact import holds_new_fact

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
STALL = LedgerEntry(instant=NOW, event=InboxRecorded(fingerprint="stall:shop:shop_w1:S3", kind="stall", project="shop"))
STATE = LedgerEntry(instant=NOW, event=TaskState(wave="shop_w1", task="S3", state="verified", reason=None))


class HoldsNewFactTest(unittest.TestCase):
    def test_should_tell_a_fact_recorded_for_the_first_time_from_one_the_inbox_already_held(self):
        # Arrange
        for name, entries, known, expected in [
            ("nothing recorded", (STATE,), 1, False),
            ("a state", (STALL, STATE), 1, True),
            ("a first stall", (STATE, STALL), 1, True),
            ("a stall recorded before", (STALL, STATE, STALL), 2, False),
        ]:
            with self.subTest(name):
                # Act
                found = holds_new_fact(entries, known)

                # Assert
                self.assertEqual(found, expected)
