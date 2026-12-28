import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.git.read_last_move import read_last_move
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

NEWEST_REFLOG_ENTRY = (
    "git",
    "reflog",
    "show",
    "-1",
    "--date=iso-strict",
    "--format=%gd",
    "refs/heads/worktree-agent-d1",
    "--",
)


class ReadLastMoveTest(unittest.TestCase):
    def test_should_read_the_date_of_the_newest_entry_of_the_reflog(self):
        # Arrange
        git = RecordingProcessRunner(
            {NEWEST_REFLOG_ENTRY: ProcessAnswer(stdout="worktree-agent-d1@{2026-11-01T11:00:00+01:00}\n")}
        )

        # Act
        last_move = read_last_move(git, Path("/srv/shop"), "worktree-agent-d1")

        # Assert
        self.assertEqual(last_move, datetime(2026, 11, 1, 10, 0, tzinfo=UTC))

    def test_should_read_no_date_from_a_reflog_that_holds_no_entry(self):
        # Arrange
        git = RecordingProcessRunner({NEWEST_REFLOG_ENTRY: ProcessAnswer(stdout="")})

        # Act
        last_move = read_last_move(git, Path("/srv/shop"), "worktree-agent-d1")

        # Assert
        self.assertIsNone(last_move)
