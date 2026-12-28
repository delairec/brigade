import json
import tempfile
import unittest
from pathlib import Path

from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.unanswered_login import UnansweredLogin
from brigade.waves.write_forge_account_record import write_forge_account_record


class WriteForgeAccountRecordTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "forge-account.json"

    def test_should_write_what_the_tick_found_of_the_forge_account(self):
        # Arrange
        record = ForgeAccountRecord(
            unavailabilities_answered=2,
            unanswered=(UnansweredLogin(login="octo-bot", finding="token_not_given"),),
            refused_tokens=("digest-of-a-token",),
        )

        # Act
        write_forge_account_record(self.path, record)

        # Assert
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8")),
            {
                "schema_version": 1,
                "unavailabilities_answered": 2,
                "unanswered": [{"login": "octo-bot", "finding": "token_not_given"}],
                "refused_tokens": ["digest-of-a-token"],
            },
        )
