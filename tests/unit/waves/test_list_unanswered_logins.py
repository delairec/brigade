import unittest
from datetime import UTC, datetime

from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.list_unanswered_logins import list_unanswered_logins
from brigade.waves.unanswered_login import UnansweredLogin

NOON = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
BUILD_UNAVAILABLE = LedgerEntry(instant=NOON, event=ForgeAccountUnavailable(login="octo-build", key="build"))
CLI_UNAVAILABLE = LedgerEntry(instant=NOON, event=ForgeAccountUnavailable(login="octo-cli", key="cli"))
REFUSED = UnansweredLogin(login="octo-review", finding="token_refused")


class ListUnansweredLoginsTest(unittest.TestCase):
    def test_should_name_the_logins_the_last_tick_found_unanswered(self):
        # Act
        unanswered = list_unanswered_logins((CLI_UNAVAILABLE,), ForgeAccountRecord(unanswered=(REFUSED,)))

        # Assert
        self.assertEqual(unanswered, (UnansweredLogin(login="octo-review", finding="token_refused"),))

    def test_should_name_the_login_last_recorded_unavailable_until_a_tick_asks_it_again(self):
        # Act
        unanswered = list_unanswered_logins((BUILD_UNAVAILABLE, CLI_UNAVAILABLE), ForgeAccountRecord())

        # Assert
        self.assertEqual(unanswered, (UnansweredLogin(login="octo-cli", finding="token_not_given"),))

    def test_should_name_no_login_once_the_account_answered(self):
        # Act
        unanswered = list_unanswered_logins((CLI_UNAVAILABLE,), ForgeAccountRecord(unavailabilities_answered=1))

        # Assert
        self.assertEqual(unanswered, ())
