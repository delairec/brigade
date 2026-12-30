import json
import tempfile
import unittest
from pathlib import Path

from brigade.system.registered_tool import RegisteredTool
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.write_commit_checks import write_commit_checks


class WriteCommitChecksTest(unittest.TestCase):
    def test_should_keep_by_project_and_commit_each_command_with_the_tools_they_ran_with(self):
        # Arrange
        state_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        checks = CommitChecks(
            project="oak",
            commit="c0ffee",
            results=(CommandResult(command="npm test", exit_code=1),),
            tools=(
                RegisteredTool(name="node", path="/opt/node", found=True),
                RegisteredTool(name="npm", path="/opt/npm", found=False),
            ),
        )

        # Act
        write_commit_checks(state_root, checks)

        # Assert
        record = state_root / "commit-checks" / "oak" / "c0ffee.json"
        self.assertEqual(
            json.loads(record.read_text(encoding="utf-8")),
            {
                "schema_version": 1,
                "project": "oak",
                "commit": "c0ffee",
                "checks": [{"command": "npm test", "exit_code": 1}],
                "tools": [
                    {"name": "node", "path": "/opt/node", "found": True},
                    {"name": "npm", "path": "/opt/npm", "found": False},
                ],
            },
        )
