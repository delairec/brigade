import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.tick.actions import SignalUndatedBranch
from brigade.tick.record_undated_branch import record_undated_branch
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime

NOW = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)


class RecordUndatedBranchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = create_test_paths(Path(directory.name))

    def test_should_record_the_branch_as_a_signal_of_its_own_kind_saying_why_it_is_kept(self):
        # Arrange
        action = SignalUndatedBranch(project="shop", branch="worktree-agent-d1", head="d1d1d1d")

        # Act
        record_undated_branch(create_test_runtime(self.paths, now=NOW), action)

        # Assert
        self.assertEqual(
            read_inbox(self.paths.state_root, NOW),
            (
                Signal(
                    id="2010c53de9b26405f7a0f7ca76482037db3910b3705b9cf4cd82059d8be1e373",
                    fingerprint="undated_branch:shop:worktree-agent-d1:d1d1d1d",
                    kind="undated_branch",
                    project="shop",
                    count=1,
                    age_s=0,
                    status="new",
                    evidence={
                        "project": "shop",
                        "branch": "worktree-agent-d1",
                        "head": "d1d1d1d",
                        "reason": "git no longer holds the date of its last move, so brigade cannot tell that it has"
                        " not moved for seven days",
                    },
                ),
            ),
        )
