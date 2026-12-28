import unittest
from pathlib import Path

from brigade.git.holds_every_commit import CommitsSearch, holds_every_commit
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

COMMITS_OUTSIDE_BOTH = ("git", "rev-list", "c0ffee1", "--not", "c0ffee9", "origin/main")
COMMITS_OUTSIDE_BOTH_AND_THE_REMOTES = (*COMMITS_OUTSIDE_BOTH, "--remotes")
PATCHES_FOUND_IN_THE_PULL_REQUEST = ("git", "cherry", "c0ffee9", "c0ffee1")
PATCHES_FOUND_IN_MAIN = ("git", "cherry", "origin/main", "c0ffee1")
SEARCH = CommitsSearch(repository=Path("/srv/shop"), head="c0ffee1", refs=("c0ffee9", "origin/main"))


class HoldsEveryCommitTest(unittest.TestCase):
    def test_should_find_a_commit_by_its_ancestry_or_by_its_patch_in_one_of_the_refs(self):
        for case, outside, in_the_pull_request, in_main, held in [
            ("every commit is an ancestor", "", "", "", True),
            ("every other commit was rewritten", "c0ffee1\nc0ffee0\n", "- c0ffee0\n- c0ffee1\n", "", True),
            (
                "each ref holds one of the patches",
                "c0ffee1\nc0ffee0\n",
                "- c0ffee0\n+ c0ffee1\n",
                "+ c0ffee0\n- c0ffee1\n",
                True,
            ),
            (
                "a commit is in neither ref",
                "c0ffee1\nc0ffee0\n",
                "- c0ffee0\n+ c0ffee1\n",
                "- c0ffee0\n+ c0ffee1\n",
                False,
            ),
            ("a merge commit is listed under neither mark", "c0ffee1\nc0ffee0\n", "- c0ffee0\n", "- c0ffee0\n", False),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        COMMITS_OUTSIDE_BOTH: ProcessAnswer(stdout=outside),
                        PATCHES_FOUND_IN_THE_PULL_REQUEST: ProcessAnswer(stdout=in_the_pull_request),
                        PATCHES_FOUND_IN_MAIN: ProcessAnswer(stdout=in_main),
                    }
                )

                # Act
                answer = holds_every_commit(git, SEARCH)

                # Assert
                self.assertEqual(answer, held)

    def test_should_look_for_the_ancestry_on_the_remote_branches_too_when_asked(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                COMMITS_OUTSIDE_BOTH: ProcessAnswer(stdout="c0ffee1\n"),
                COMMITS_OUTSIDE_BOTH_AND_THE_REMOTES: ProcessAnswer(stdout=""),
            }
        )
        search = CommitsSearch(
            repository=Path("/srv/shop"), head="c0ffee1", refs=("c0ffee9", "origin/main"), on_the_remotes_too=True
        )

        # Act
        answer = holds_every_commit(git, search)

        # Assert
        self.assertEqual(answer, True)
