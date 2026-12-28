import unittest
from datetime import UTC, datetime

from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.wave_resumed import WaveResumed
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.is_forge_account_unavailable import is_forge_account_unavailable

UNAVAILABLE = ForgeAccountUnavailable(login="octo-bot", key="cli")
AT_TWELVE = LedgerEntry(instant=datetime(2026, 12, 27, 12, 0, tzinfo=UTC), event=UNAVAILABLE)
AT_FOURTEEN = LedgerEntry(instant=datetime(2026, 12, 27, 14, 0, tzinfo=UTC), event=UNAVAILABLE)
RESUMED_AT_THIRTEEN = LedgerEntry(
    instant=datetime(2026, 12, 27, 13, 0, tzinfo=UTC), event=WaveResumed(wave="shop_w1", reason="forge_account")
)
QUOTA_RESUMED_AT_THIRTEEN = LedgerEntry(
    instant=datetime(2026, 12, 27, 13, 0, tzinfo=UTC), event=WaveResumed(wave="shop_w1", reason="quota")
)


class IsForgeAccountUnavailableTest(unittest.TestCase):
    def test_should_hold_an_unavailability_until_a_resume_or_an_answer_of_the_account(self):
        # Arrange
        rows = [
            ("no unavailability", (), 0, False),
            ("no unavailability left of those answered", (), 1, False),
            ("an unavailability", (AT_TWELVE,), 0, True),
            ("an unavailability before a resume", (AT_TWELVE, RESUMED_AT_THIRTEEN), 0, False),
            ("an unavailability before a resume of the quota", (AT_TWELVE, QUOTA_RESUMED_AT_THIRTEEN), 0, True),
            ("an unavailability after a resume", (RESUMED_AT_THIRTEEN, AT_FOURTEEN), 0, True),
            ("an answered unavailability", (AT_TWELVE,), 1, False),
            ("an answered unavailability dated past the resume", (AT_FOURTEEN, RESUMED_AT_THIRTEEN), 1, False),
            ("an unavailability after the answered one", (AT_TWELVE, AT_FOURTEEN), 1, True),
        ]
        for name, entries, answered, expected in rows:
            with self.subTest(name):
                # Act
                unavailable = is_forge_account_unavailable(
                    entries, ForgeAccountRecord(unavailabilities_answered=answered)
                )

                # Assert
                self.assertEqual(unavailable, expected)
