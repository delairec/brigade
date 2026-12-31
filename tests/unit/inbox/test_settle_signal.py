import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.read_inbox import Signal
from brigade.inbox.settle_signal import settle_signal
from tests.unit.create_test_paths import create_test_paths
from tests.unit.inbox.create_inbox_lines_reader import create_inbox_lines_reader

NOW = datetime(2026, 10, 24, 9, 0, tzinfo=UTC)
SETTLED_LINE = {
    "schema_version": 1,
    "ts": "2026-10-24T09:00:00Z",
    "event": "dismissed",
    "fingerprint": "optional_check:oak:preview",
    "settled": True,
}


def create_signal(status: str) -> Signal:
    return Signal(
        id="0123",
        fingerprint="optional_check:oak:preview",
        kind="optional_check",
        project="oak",
        count=1,
        age_s=60,
        status=status,
        evidence={},
    )


class SettleSignalTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = create_test_paths(Path(directory.name))
        self.read_lines = create_inbox_lines_reader(self.paths.state_root)

    def test_should_dismiss_a_new_signal_as_settled_and_record_its_dismissal_in_the_ledger(self):
        # Act
        settle_signal(self.paths, NOW, create_signal("new"))

        # Assert
        self.assertEqual(self.read_lines(), [SETTLED_LINE])
        [ledger] = (self.paths.state_root / "ledger").glob("*.jsonl")
        self.assertEqual(json.loads(ledger.read_text(encoding="utf-8"))["event"], "inbox.dismissed")

    def test_should_settle_a_signal_the_user_dismissed_with_no_second_dismissal_in_the_ledger(self):
        # Act
        settle_signal(self.paths, NOW, create_signal("dismissed"))

        # Assert
        self.assertEqual(self.read_lines(), [SETTLED_LINE])
        self.assertFalse((self.paths.state_root / "ledger").exists())
