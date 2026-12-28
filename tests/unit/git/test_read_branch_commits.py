import unittest
from pathlib import Path

from brigade.git.read_branch_commits import RemoteReading, read_branch_commits
from brigade.system.run_process import ProcessRequest
from tests.unit.commands.command_runtime import answer

LISTED = (
    "1111111111111111111111111111111111111111\trefs/heads/main\n"
    "2222222222222222222222222222222222222222\trefs/heads/feature/S3-task\n"
)


class GitDouble:
    def __init__(self, listed: str):
        self.listed = listed
        self.requests = []

    def run(self, request: ProcessRequest):
        self.requests.append(request)
        return answer(request, self.listed)


class ReadBranchCommitsTest(unittest.TestCase):
    def test_should_read_the_commit_of_each_branch_of_the_remote_in_one_listing(self):
        # Arrange
        git = GitDouble(LISTED)
        reading = RemoteReading(repository=Path("/srv/shop"), remote="origin", environment={"GH_TOKEN": "t0ken"})

        # Act
        commits = read_branch_commits(git.run, reading)

        # Assert
        self.assertEqual(
            commits,
            {
                "main": "1111111111111111111111111111111111111111",
                "feature/S3-task": "2222222222222222222222222222222222222222",
            },
        )
        self.assertEqual(
            git.requests,
            [
                ProcessRequest(
                    argv=("git", "ls-remote", "--quiet", "--heads", "origin"),
                    cwd="/srv/shop",
                    timeout_s=60.0,
                    environment={"GH_TOKEN": "t0ken"},
                )
            ],
        )
