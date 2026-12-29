import re
import tempfile
import unittest
from pathlib import Path

from tests.cli.temporary_machine import CLONE_ENTRY_POINT, TemporaryMachine

TERMINAL_WIDE_ENOUGH_FOR_ONE_LINE_PER_HELP = "200"


class HelpTestCase(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.machine = TemporaryMachine(Path(root.name).resolve())

    def run_help(self, *arguments: str):
        environment = {**self.machine.describe_environment(), "COLUMNS": TERMINAL_WIDE_ENOUGH_FOR_ONE_LINE_PER_HELP}
        return self.machine.run_brigade(CLONE_ENTRY_POINT, *arguments, "--help", environment=environment)

    def assert_listed(self, page: str, name: str, expected_help: str) -> None:
        self.assertRegex(page, rf"\n +{name}\s+{re.escape(expected_help)}\n")


class BrigadeHelpTest(HelpTestCase):
    def test_should_list_each_command_with_the_help_its_record_declares(self):
        # Arrange
        rows = [
            ("adapter", "answer one operation of the configured client adapter, or print the matrix of every adapter"),
            (
                "corpus",
                "read a registered project's tree at a branch, a SHA or a worktree; -- <awawa args> runs awawa there",
            ),
            ("doctor", "inspect the prerequisites and report the optional items with their fallback"),
            ("init", "create the registry repository, its schema and config.toml"),
            ("ledger", "read the event ledger: an overview, a task or a project"),
            ("project", "register the projects brigade works on, list and show them"),
            ("role", "list, show and lint the roles each slot resolves to"),
            (
                "run",
                "start a procedure as a slot through the client adapter, list the runs, show one, stop one and prune them",
            ),
            ("scheduler", "install what fires the tick, report it, and wake it"),
            ("tick", "decide and apply what the facts call for, once or in a loop"),
        ]

        # Act
        completed = self.run_help()

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        for name, expected_help in rows:
            with self.subTest(command=name):
                self.assert_listed(completed.stdout, name, expected_help)


class ContextCommandsHelpTest(HelpTestCase):
    def test_should_say_context_in_the_help_of_each_context_command(self):
        # Arrange
        rows = [
            ("build", "print the starting context of a build run in the worktree of its task"),
            ("plan", "print the context a planner reads to plan a request"),
            ("study", "print the context a judging run answers from, and write it to the run directory"),
        ]
        for group, expected_help in rows:
            with self.subTest(group=group):
                # Act
                completed = self.run_help(group)

                # Assert
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assert_listed(completed.stdout, "context", expected_help)


class ReviewHelpTest(HelpTestCase):
    def test_should_call_the_judging_of_a_pull_request_its_review(self):
        # Arrange
        rows = [
            ("context", "print in one read what the review of the pull request of a task judges"),
            ("verdict", "validate the verdict of the review of the pull request of a task and record it"),
        ]

        # Act
        completed = self.run_help("review")

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        for name, expected_help in rows:
            with self.subTest(subcommand=name):
                self.assert_listed(completed.stdout, name, expected_help)


class BrigadeCorpusHelpTest(HelpTestCase):
    def test_should_print_the_help_of_the_awawa_passthrough_under_its_options(self):
        # Act
        completed = self.run_help("corpus")

        # Assert
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(
            completed.stdout,
            r"\noptions:\n(?:.+\n)+\n"
            + re.escape(
                "-- <awawa args>: run awawa in a registered project's tree"
                " and pass its stdout, stderr and exit code through"
            )
            + r"\n\Z",
        )
