import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.git.list_worktrees import Worktree
from brigade.tick.read_unproposed_branches import (
    UnproposedBranchesReading,
    UnproposedBranchFacts,
    read_unproposed_branches,
)
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

NOW = datetime(2026, 11, 14, 10, 0, tzinfo=UTC)
FETCH_OF_MAIN = ("git", "fetch", "--quiet", "origin", "main")
REFLOG_OF_D1 = (
    "git",
    "reflog",
    "show",
    "-1",
    "--date=iso-strict",
    "--format=%gd",
    "refs/heads/worktree-agent-d1",
    "--",
)
MOVED_EIGHT_DAYS_AGO = "worktree-agent-d1@{2026-11-06T10:00:00+00:00}\n"
REFLOG_WITHOUT_ENTRY = ""
MAIN_CHECKOUT_ON_MAIN = Worktree(path=Path("/srv/shop"), head="a0a0a0a", branch="main", detached=False, locked=False)
WORKTREE_ON_D1 = Worktree(
    path=Path("/srv/shop/.claude/worktrees/d1"),
    head="d1d1d1d",
    branch="worktree-agent-d1",
    detached=False,
    locked=False,
)
MAIN_CHECKOUT_ON_D1 = Worktree(
    path=Path("/srv/shop"), head="d1d1d1d", branch="worktree-agent-d1", detached=False, locked=False
)


def list_within(ref: str) -> tuple[str, ...]:
    return ("git", "for-each-ref", "--merged", ref, "--format=%(objectname) %(refname:lstrip=2)", "refs/heads")


def create_shop(forge: str) -> Entity:
    return Entity(
        name="shop",
        fields=(
            EntityField(name="PATH", value="/srv/shop"),
            EntityField(name="MAIN", value="main"),
            EntityField(name="FORGE", value=forge),
        ),
    )


def create_reading(
    forge: str = "github",
    branches: tuple[str, ...] = ("worktree-agent-d1",),
    worktrees: tuple[Worktree, ...] = (MAIN_CHECKOUT_ON_MAIN,),
    excluded: frozenset = frozenset(),
) -> UnproposedBranchesReading:
    return UnproposedBranchesReading(
        project=create_shop(forge),
        branches=branches,
        worktrees=worktrees,
        excluded_branches=excluded,
        read_environment=lambda project, key: {"GH_TOKEN": f"token of {key}"},
        now=NOW,
    )


WITHIN_MAIN = "a0a0a0a main\nd1d1d1d worktree-agent-d1\n"
BRANCHES_LEFT_AS_THEY_ARE = [
    ("a worktree holds it", create_reading(worktrees=(MAIN_CHECKOUT_ON_MAIN, WORKTREE_ON_D1)), WITHIN_MAIN),
    ("the main checkout holds it", create_reading(worktrees=(MAIN_CHECKOUT_ON_D1,)), WITHIN_MAIN),
    ("the ledger records it", create_reading(excluded=frozenset({("shop", "worktree-agent-d1")})), WITHIN_MAIN),
    ("it holds a commit outside the main branch", create_reading(), "a0a0a0a main\n"),
    ("it heads a pull request", create_reading(branches=("another",)), WITHIN_MAIN),
    ("it is the main branch", create_reading(branches=("main",), worktrees=(WORKTREE_ON_D1,)), "a0a0a0a main\n"),
]


class ReadUnproposedBranchesTest(unittest.TestCase):
    def test_should_read_a_branch_the_main_branch_contains_unmoved_for_more_than_seven_days(self):
        for forge, main in [("github", "origin/main"), ("none", "main")]:
            with self.subTest(forge=forge):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        list_within(main): ProcessAnswer(stdout="a0a0a0a main\nd1d1d1d worktree-agent-d1\n"),
                        REFLOG_OF_D1: ProcessAnswer(stdout=MOVED_EIGHT_DAYS_AGO),
                    }
                )

                # Act
                branches = read_unproposed_branches(git, create_reading(forge=forge))

                # Assert
                self.assertEqual(
                    branches,
                    (
                        UnproposedBranchFacts(
                            project="shop",
                            branch="worktree-agent-d1",
                            head="d1d1d1d",
                            last_move=datetime(2026, 11, 6, 10, 0, tzinfo=UTC),
                        ),
                    ),
                )

    def test_should_fetch_the_main_branch_of_the_forge_as_the_login_of_the_cli_before_it_reads_it(self):
        # Arrange
        git = RecordingProcessRunner()

        # Act
        read_unproposed_branches(git, create_reading())

        # Assert
        self.assertEqual(git.list_argvs(), [FETCH_OF_MAIN, list_within("origin/main")])
        self.assertEqual(git.requests[0].environment, {"GH_TOKEN": "token of cli"})

    def test_should_read_a_branch_whose_reflog_holds_no_entry_as_undated(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                list_within("origin/main"): ProcessAnswer(stdout="d1d1d1d worktree-agent-d1\n"),
                REFLOG_OF_D1: ProcessAnswer(stdout=REFLOG_WITHOUT_ENTRY),
            }
        )

        # Act
        branches = read_unproposed_branches(git, create_reading())

        # Assert
        self.assertEqual(
            branches,
            (UnproposedBranchFacts(project="shop", branch="worktree-agent-d1", head="d1d1d1d", last_move=None),),
        )

    def test_should_leave_out_a_branch_that_moved_or_was_created_within_seven_days(self):
        for case, reflog in [
            ("moved three days ago", "worktree-agent-d1@{2026-11-11T10:00:00+00:00}\n"),
            ("created an hour ago on an older commit", "worktree-agent-d1@{2026-11-14T09:00:00+00:00}\n"),
            ("moved seven days ago to the second", "worktree-agent-d1@{2026-11-07T10:00:00+00:00}\n"),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        list_within("origin/main"): ProcessAnswer(stdout="d1d1d1d worktree-agent-d1\n"),
                        REFLOG_OF_D1: ProcessAnswer(stdout=reflog),
                    }
                )

                # Act
                branches = read_unproposed_branches(git, create_reading())

                # Assert
                self.assertEqual(branches, ())

    def test_should_leave_out_a_branch_held_recorded_or_outside_the_main_branch(self):
        for case, reading, listing in BRANCHES_LEFT_AS_THEY_ARE:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        list_within("origin/main"): ProcessAnswer(stdout=listing),
                        REFLOG_OF_D1: ProcessAnswer(stdout=MOVED_EIGHT_DAYS_AGO),
                    }
                )

                # Act
                branches = read_unproposed_branches(git, reading)

                # Assert
                self.assertEqual(branches, ())

    def test_should_leave_out_such_a_branch_when_its_last_move_cannot_be_dated_either(self):
        for case, reading, listing in BRANCHES_LEFT_AS_THEY_ARE:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        list_within("origin/main"): ProcessAnswer(stdout=listing),
                        REFLOG_OF_D1: ProcessAnswer(stdout=REFLOG_WITHOUT_ENTRY),
                    }
                )

                # Act
                branches = read_unproposed_branches(git, reading)

                # Assert
                self.assertEqual(branches, ())

    def test_should_read_a_branch_another_project_records_in_the_ledger(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                list_within("origin/main"): ProcessAnswer(stdout="d1d1d1d worktree-agent-d1\n"),
                REFLOG_OF_D1: ProcessAnswer(stdout=MOVED_EIGHT_DAYS_AGO),
            }
        )
        reading = create_reading(excluded=frozenset({("garden", "worktree-agent-d1")}))

        # Act
        branches = read_unproposed_branches(git, reading)

        # Assert
        self.assertEqual(branches[0].branch, "worktree-agent-d1")

    def test_should_ask_git_nothing_when_no_branch_can_be_removed(self):
        # Arrange
        git = RecordingProcessRunner()

        # Act
        read_unproposed_branches(git, create_reading(branches=("main",)))

        # Assert
        self.assertEqual(git.list_argvs(), [])


class UnproposedBranchFactsTest(unittest.TestCase):
    def test_should_carry_its_facts_in_its_document(self):
        for last_move, written in [(datetime(2026, 11, 6, 10, 0, tzinfo=UTC), "2026-11-06T10:00:00Z"), (None, None)]:
            with self.subTest(last_move=last_move):
                # Arrange
                facts = UnproposedBranchFacts(
                    project="shop", branch="worktree-agent-d1", head="d1d1d1d", last_move=last_move
                )

                # Act
                document = facts.to_document()

                # Assert
                self.assertEqual(
                    document,
                    {"project": "shop", "branch": "worktree-agent-d1", "head": "d1d1d1d", "last_move": written},
                )
