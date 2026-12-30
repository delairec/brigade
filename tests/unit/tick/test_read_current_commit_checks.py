import json
import tempfile
import unittest
from pathlib import Path

from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.registered_tool import RegisteredTool
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.read_current_commit_checks import read_current_commit_checks
from tests.unit.create_test_paths import create_test_paths

NODE_NOT_FOUND = {"name": "node", "path": "/nonexistent/node", "found": False}


class ReadCurrentCommitChecksTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        link_registered_tools(self.paths, {"node": "/nonexistent/node"})

    def keep_result(self, exit_code: int, tools: list[dict]) -> None:
        self.keep_checks([{"command": "npm test", "exit_code": exit_code}], tools)

    def keep_checks(self, checks: list[dict], tools: list[dict]) -> None:
        record = self.paths.state_root / "commit-checks" / "oak" / "c0ffee.json"
        record.parent.mkdir(parents=True)
        document = {
            "schema_version": 1,
            "project": "oak",
            "commit": "c0ffee",
            "checks": checks,
            "tools": tools,
        }
        record.write_text(json.dumps(document), encoding="utf-8")

    def test_should_leave_out_a_red_result_obtained_with_other_tools(self):
        # Arrange
        no_tool_registered = []
        self.keep_result(1, no_tool_registered)

        # Act
        checks = read_current_commit_checks(self.paths, "oak", "c0ffee")

        # Assert
        self.assertIsNone(checks)

    def test_should_leave_out_a_result_one_command_of_which_failed_with_other_tools(self):
        # Arrange
        no_tool_registered = []
        one_failed = [{"command": "npm run lint", "exit_code": 0}, {"command": "npm test", "exit_code": 1}]
        self.keep_checks(one_failed, no_tool_registered)

        # Act
        checks = read_current_commit_checks(self.paths, "oak", "c0ffee")

        # Assert
        self.assertIsNone(checks)

    def test_should_keep_a_red_result_obtained_with_the_tools_registered_now(self):
        # Arrange
        self.keep_result(1, [NODE_NOT_FOUND])

        # Act
        checks = read_current_commit_checks(self.paths, "oak", "c0ffee")

        # Assert
        self.assertEqual(
            checks,
            CommitChecks(
                project="oak",
                commit="c0ffee",
                results=(CommandResult(command="npm test", exit_code=1),),
                tools=(RegisteredTool(name="node", path="/nonexistent/node", found=False),),
            ),
        )

    def test_should_keep_a_green_result_obtained_with_other_tools(self):
        # Arrange
        no_tool_registered = []
        self.keep_result(0, no_tool_registered)

        # Act
        checks = read_current_commit_checks(self.paths, "oak", "c0ffee")

        # Assert
        self.assertEqual(checks.results, (CommandResult(command="npm test", exit_code=0),))

    def test_should_find_no_result_for_a_commit_never_checked(self):
        # Act
        checks = read_current_commit_checks(self.paths, "oak", "c0ffee")

        # Assert
        self.assertIsNone(checks)
