import tempfile
import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.unanswered_login import UnansweredLogin


class ReadForgeAccountRecordTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "forge-account.json"

    def test_should_read_what_the_last_tick_found(self):
        # Arrange
        self.path.write_text(
            '{"schema_version": 1, "unavailabilities_answered": 2,'
            ' "unanswered": [{"login": "octo-bot", "finding": "token_refused"}],'
            ' "refused_tokens": ["digest-of-a-token"]}',
            encoding="utf-8",
        )

        # Act
        record = read_forge_account_record(self.path)

        # Assert
        self.assertEqual(
            record,
            ForgeAccountRecord(
                unavailabilities_answered=2,
                unanswered=(UnansweredLogin(login="octo-bot", finding="token_refused"),),
                refused_tokens=("digest-of-a-token",),
            ),
        )

    def test_should_read_no_finding_before_any_tick_asked_the_account(self):
        # Act
        record = read_forge_account_record(self.path)

        # Assert
        self.assertEqual(record, ForgeAccountRecord(unavailabilities_answered=0, unanswered=(), refused_tokens=()))

    def test_should_refuse_a_file_holding_no_such_record(self):
        # Arrange
        rows = [
            ("not JSON", "{", "not a JSON document"),
            (
                "an unknown finding",
                (
                    '{"schema_version": 1, "unavailabilities_answered": 0,'
                    ' "unanswered": [{"login": "octo-bot", "finding": "asleep"}], "refused_tokens": []}'
                ),
                "finding",
            ),
            (
                "no list of the refused tokens",
                '{"schema_version": 1, "unavailabilities_answered": 0, "unanswered": []}',
                "lacks the key refused_tokens",
            ),
        ]
        for name, content, problem in rows:
            with self.subTest(name):
                self.path.write_text(content, encoding="utf-8")

                # Act
                with self.assertRaises(BrigadeError) as refusal:
                    read_forge_account_record(self.path)

                # Assert
                self.assertIn(f"{self.path} is not a forge account record: ", str(refusal.exception))
                self.assertIn(problem, str(refusal.exception))
