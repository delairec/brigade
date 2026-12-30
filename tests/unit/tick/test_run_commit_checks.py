import json
import tempfile
import unittest
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.registered_tool import RegisteredTool
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.run_commit_checks import run_commit_checks
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.scripted_processes import ScriptedProcesses

CHECKOUT = Path("/srv/oak/.brigade/worktrees/check-c0ffee")
PROJECT = Entity(name="oak", fields=(EntityField(name="PATH", value="/srv/oak"),))


class RunCommitChecksTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.processes = ScriptedProcesses()
        self.runtime = create_test_runtime(create_test_paths(self.root), run_process=self.processes)
        self.processes.answer_recipes(CHECKOUT, {"setup": (("npm", "ci"),), "acceptance": (("npm", "test"),)})
        self.processes.answer(("npm", "ci"))
        self.processes.answer(("npm", "test"), exit_code=1)
        self.processes.answer(("awawa", "fmt", "--check", "."))
        self.processes.answer(("awawa", "lint", "--strict", "."))

    def test_should_return_each_step_of_the_setup_then_of_the_acceptance_then_each_check_of_the_corpus_with_its_exit_code(
        self,
    ):
        # Act
        checks = run_commit_checks(self.runtime, PROJECT, CHECKOUT, "c0ffee")

        # Assert
        self.assertEqual(
            checks,
            CommitChecks(
                project="oak",
                commit="c0ffee",
                results=(
                    CommandResult(command="npm ci", exit_code=0),
                    CommandResult(command="npm test", exit_code=1),
                    CommandResult(command="awawa fmt --check .", exit_code=0),
                    CommandResult(command="awawa lint --strict .", exit_code=0),
                ),
            ),
        )

    def test_should_write_the_record_under_the_state_root_by_project_and_commit(self):
        # Act
        run_commit_checks(self.runtime, PROJECT, CHECKOUT, "c0ffee")

        # Assert
        record = self.runtime.paths.state_root / "commit-checks" / "oak" / "c0ffee.json"
        self.assertEqual(
            json.loads(record.read_text(encoding="utf-8")),
            {
                "schema_version": 1,
                "project": "oak",
                "commit": "c0ffee",
                "checks": [
                    {"command": "npm ci", "exit_code": 0},
                    {"command": "npm test", "exit_code": 1},
                    {"command": "awawa fmt --check .", "exit_code": 0},
                    {"command": "awawa lint --strict .", "exit_code": 0},
                ],
                "tools": [],
            },
        )

    def test_should_name_a_step_of_the_setup_quoting_an_argument_that_holds_a_space(self):
        # Arrange
        self.processes.answer_recipes(CHECKOUT, {"setup": (("npm", "ci", "--omit", "dev deps"),)})
        self.processes.answer(("npm", "ci", "--omit", "dev deps"))

        # Act
        checks = run_commit_checks(self.runtime, PROJECT, CHECKOUT, "c0ffee")

        # Assert
        self.assertEqual(checks.results[0], CommandResult(command="npm ci --omit 'dev deps'", exit_code=0))

    def test_should_record_each_registered_tool_it_ran_with_and_whether_its_path_was_found(self):
        # Arrange
        create_executable(self.root / "node")
        link_registered_tools(self.runtime.paths, {"node": f"{self.root}/node", "npm": f"{self.root}/npm"})

        # Act
        run_commit_checks(self.runtime, PROJECT, CHECKOUT, "c0ffee")

        # Assert
        record = self.runtime.paths.state_root / "commit-checks" / "oak" / "c0ffee.json"
        self.assertEqual(
            json.loads(record.read_text(encoding="utf-8"))["tools"],
            [
                {"name": "node", "path": f"{self.root}/node", "found": True},
                {"name": "npm", "path": f"{self.root}/npm", "found": False},
            ],
        )

    def test_should_record_as_not_found_a_tool_whose_path_went_while_the_commands_ran(self):
        # Arrange
        node = create_executable(self.root / "node")
        link_registered_tools(self.runtime.paths, {"node": str(node)})

        def remove_node_while_testing(request):
            node.unlink()
            return 1, "", ""

        self.processes.answer_by(("npm", "test"), remove_node_while_testing)

        # Act
        checks = run_commit_checks(self.runtime, PROJECT, CHECKOUT, "c0ffee")

        # Assert
        self.assertEqual(checks.tools, (RegisteredTool(name="node", path=str(node), found=False),))
