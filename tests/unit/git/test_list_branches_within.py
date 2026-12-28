import unittest
from pathlib import Path

from brigade.git.list_branches_within import LocalBranch, list_branches_within
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

BRANCHES_WITHIN_MAIN = (
    "git",
    "for-each-ref",
    "--merged",
    "origin/main",
    "--format=%(objectname) %(refname:lstrip=2)",
    "refs/heads",
)


class ListBranchesWithinTest(unittest.TestCase):
    def test_should_list_the_local_branches_whose_head_the_ref_contains(self):
        # Arrange
        git = RecordingProcessRunner(
            {BRANCHES_WITHIN_MAIN: ProcessAnswer(stdout="a0a0a0a main\nd1d1d1d worktree-agent-d1\n")}
        )

        # Act
        branches = list_branches_within(git, Path("/srv/shop"), "origin/main")

        # Assert
        self.assertEqual(
            branches, (LocalBranch(name="main", head="a0a0a0a"), LocalBranch(name="worktree-agent-d1", head="d1d1d1d"))
        )
