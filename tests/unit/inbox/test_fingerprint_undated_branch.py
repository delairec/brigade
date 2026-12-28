import unittest

from brigade.inbox.fingerprint_undated_branch import fingerprint_undated_branch


class FingerprintUndatedBranchTest(unittest.TestCase):
    def test_should_name_the_project_the_branch_and_its_head(self):
        # Act
        fingerprint = fingerprint_undated_branch("shop", "worktree-agent-d1", "d1d1d1d")

        # Assert
        self.assertEqual(fingerprint, "undated_branch:shop:worktree-agent-d1:d1d1d1d")
