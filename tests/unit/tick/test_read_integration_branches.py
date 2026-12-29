import contextlib
import dataclasses
import io
import json
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import CommandFailed, PullRequestCompareFailed
from brigade.ledger.branch_base_gone import BranchBaseGone
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.milestone_branch_cut import MilestoneBranchCut
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.wave_cancelled import WaveCancelled
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_started import WaveStarted
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.read_integration_branches import (
    IntegrationBranchFacts,
    IntegrationBranchReading,
    read_integration_branches,
)
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

INSTANT = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
CUT_OF_M4 = LedgerEntry(
    instant=INSTANT,
    event=MilestoneBranchCut(project="shop", milestone="M4", branch="integration/tides", login="clauche-bot"),
)
CLOSE_OF_M4 = LedgerEntry(instant=INSTANT, event=MilestoneClosed(project="shop", milestone="M4", pr=90))
START_OF_W3 = LedgerEntry(
    instant=INSTANT,
    event=WaveStarted(wave="shop_w3", project="shop", tasks=("S5",), branch="integration/shop_w3"),
)
START_OF_W4_WITHOUT_BRANCH = LedgerEntry(
    instant=INSTANT, event=WaveStarted(wave="shop_w4", project="shop", tasks=("S6",))
)
CLOSE_OF_W3 = LedgerEntry(instant=INSTANT, event=WaveClosed(wave="shop_w3", pr=91))
CANCEL_OF_W3 = LedgerEntry(instant=INSTANT, event=WaveCancelled(wave="shop_w3", reason="the wave branch model ended"))
CUT_OF_ANOTHER_PROJECT = LedgerEntry(
    instant=INSTANT,
    event=MilestoneBranchCut(project="garden", milestone="M1", branch="integration/seeds", login="clauche-bot"),
)
TIDES_HEAD = ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/tides")
W3_HEAD = ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/shop_w3")
TIDES_OUTSIDE_ITS_PULL_REQUEST = ("git", "rev-list", "5ff69cd", "--not", "48537f8")
TIDES_OUTSIDE_ITS_PULL_REQUEST_AND_MAIN = ("git", "rev-list", "5ff69cd", "--not", "48537f8", "main")
TIDES_OUTSIDE_MAIN = ("git", "rev-list", "5ff69cd", "--not", "main")
TIDES_FOUND_IN_ITS_PULL_REQUEST = ("git", "cherry", "48537f8", "5ff69cd")
TIDES_FOUND_IN_MAIN = ("git", "cherry", "main", "5ff69cd")
W3_OUTSIDE_ITS_MILESTONE_BRANCH = ("git", "rev-list", "9c1e2d3", "--not", "integration/currents")
W3_FOUND_IN_ITS_MILESTONE_BRANCH = ("git", "cherry", "integration/currents", "9c1e2d3")
BOTH_COMMITS_OF_TIDES = ProcessAnswer(stdout="5ff69cd\n5ff69cc\n")
WORKTREE_LISTING = ("git", "worktree", "list", "--porcelain", "-z")


def create_pull_request(state: str) -> PullRequestFacts:
    return PullRequestFacts(
        number=90,
        state=state,
        checks=(),
        review=None,
        behind=False,
        head="48537f8",
        base="main",
        updated_at=datetime(2026, 11, 3, 8, 0, tzinfo=UTC),
    )


class PullRequestReaderDouble:
    def __init__(self, pull_requests: dict):
        self._pull_requests = pull_requests

    def __call__(self, repository: str, branch: str) -> PullRequestFacts | None:
        return self._pull_requests.get((repository, branch))


class ReadIntegrationBranchesTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.repository = self.root / "shop"
        self.tides_worktree = self.repository / ".brigade" / "worktrees" / "integration-tides"
        self.w3_worktree = self.repository / ".brigade" / "worktrees" / "integration-shop_w3"
        self.state_root = self.root / "state"
        self.unread: list[str] = []
        self.shop = Entity(
            name="shop",
            fields=(EntityField(name="PATH", value=str(self.repository)), EntityField(name="MAIN", value="main")),
        )

    def create_reading(self, entries: tuple, pull_requests: dict) -> IntegrationBranchReading:
        return IntegrationBranchReading(
            entries=entries,
            projects=(self.shop,),
            worktree_root=None,
            state_root=self.state_root,
            read_pull_request=PullRequestReaderDouble(pull_requests),
            read_environment=lambda project, slot: {},
            locate_wave_base=lambda started: "integration/currents",
            is_alive=lambda run_directory: True,
            note_unread=self.unread.append,
        )

    def record_run_on(self, worktree: Path) -> None:
        run = self.state_root / "runs" / "20261105T150000Z-afb9db"
        run.mkdir(parents=True)
        (run / "run.json").write_text(json.dumps({"cwd": str(worktree)}), encoding="utf-8")


class ReadMilestoneBranchesTest(ReadIntegrationBranchesTestCase):
    def test_should_read_a_closed_milestone_branch_with_its_merged_pull_request_and_its_worktree(self):
        # Arrange
        self.tides_worktree.mkdir(parents=True)
        git = RecordingProcessRunner({TIDES_HEAD: ProcessAnswer(stdout="5ff69cd\n")})
        reading = self.create_reading(
            (CUT_OF_M4, CLOSE_OF_M4),
            {(str(self.repository), "integration/tides"): create_pull_request("merged")},
        )

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(
            branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/tides",
                    milestone="M4",
                    wave=None,
                    ended=True,
                    merged_pull_request=90,
                    merged_head="48537f8",
                    head="5ff69cd",
                    reached_forge=True,
                    worktree=str(self.tides_worktree),
                    run_live=False,
                    locked=False,
                ),
            ),
        )

    def test_should_read_an_active_milestone_branch_whose_pull_request_is_open_as_heading_no_merged_one(self):
        # Arrange
        git = RecordingProcessRunner(
            {TIDES_HEAD: ProcessAnswer(stdout="5ff69cd\n"), TIDES_OUTSIDE_MAIN: ProcessAnswer(stdout="5ff69cd\n")}
        )
        reading = self.create_reading(
            (CUT_OF_M4,), {(str(self.repository), "integration/tides"): create_pull_request("open")}
        )

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(
            branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/tides",
                    milestone="M4",
                    wave=None,
                    ended=False,
                    merged_pull_request=None,
                    merged_head=None,
                    head="5ff69cd",
                    reached_forge=False,
                    worktree=None,
                    run_live=False,
                    locked=False,
                ),
            ),
        )

    def test_should_read_no_branch_that_does_not_stand_locally(self):
        # Arrange
        git = RecordingProcessRunner({TIDES_HEAD: ProcessAnswer(exit_code=1)})
        reading = self.create_reading((CUT_OF_M4, CLOSE_OF_M4), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(branches, ())

    def test_should_read_no_branch_of_a_project_it_does_not_read(self):
        # Arrange
        git = RecordingProcessRunner()
        reading = self.create_reading((CUT_OF_ANOTHER_PROJECT,), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(branches, ())


class ReadTheForgeReachOfABranchTest(ReadIntegrationBranchesTestCase):
    def test_should_tell_whether_every_commit_of_a_milestone_branch_reached_the_forge(self):
        for case, answers, reached_forge in [
            ("within its merged pull request", {TIDES_OUTSIDE_ITS_PULL_REQUEST_AND_MAIN: BOTH_COMMITS_OF_TIDES}, True),
            ("within the main branch", {TIDES_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_TIDES}, True),
            (
                "rewritten by a rebase before its pull request merged",
                {
                    TIDES_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_TIDES,
                    TIDES_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- 5ff69cc\n- 5ff69cd\n"),
                    TIDES_OUTSIDE_ITS_PULL_REQUEST_AND_MAIN: BOTH_COMMITS_OF_TIDES,
                },
                True,
            ),
            (
                "one commit found in its pull request, the other in the main branch",
                {
                    TIDES_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_TIDES,
                    TIDES_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- 5ff69cc\n+ 5ff69cd\n"),
                    TIDES_OUTSIDE_ITS_PULL_REQUEST_AND_MAIN: BOTH_COMMITS_OF_TIDES,
                    TIDES_FOUND_IN_MAIN: ProcessAnswer(stdout="+ 5ff69cc\n- 5ff69cd\n"),
                },
                True,
            ),
            (
                "a commit of its own",
                {
                    TIDES_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_TIDES,
                    TIDES_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- 5ff69cc\n+ 5ff69cd\n"),
                    TIDES_OUTSIDE_ITS_PULL_REQUEST_AND_MAIN: BOTH_COMMITS_OF_TIDES,
                    TIDES_FOUND_IN_MAIN: ProcessAnswer(stdout="- 5ff69cc\n+ 5ff69cd\n"),
                },
                False,
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        TIDES_HEAD: ProcessAnswer(stdout="5ff69cd\n"),
                        **answers,
                    }
                )
                reading = self.create_reading(
                    (CUT_OF_M4, CLOSE_OF_M4),
                    {(str(self.repository), "integration/tides"): create_pull_request("merged")},
                )

                # Act
                branches = read_integration_branches(git, reading)

                # Assert
                self.assertEqual(branches[0].reached_forge, reached_forge)

    def test_should_tell_whether_every_commit_of_an_ended_wave_branch_reached_the_branch_of_its_milestone(self):
        for case, found, reached_forge in [
            ("rewritten by a rebase", "- 9c1e2d2\n- 9c1e2d3\n", True),
            ("a commit of its own", "- 9c1e2d2\n+ 9c1e2d3\n", False),
            ("a merge commit of its own", "- 9c1e2d2\n", False),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"),
                        W3_OUTSIDE_ITS_MILESTONE_BRANCH: ProcessAnswer(stdout="9c1e2d3\n9c1e2d2\n"),
                        W3_FOUND_IN_ITS_MILESTONE_BRANCH: ProcessAnswer(stdout=found),
                    }
                )
                reading = self.create_reading((START_OF_W3, CLOSE_OF_W3), {})

                # Act
                branches = read_integration_branches(git, reading)

                # Assert
                self.assertEqual(branches[0].reached_forge, reached_forge)

    def test_should_compare_a_wave_branch_to_the_branch_of_its_milestone(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"),
                W3_OUTSIDE_MAIN: ProcessAnswer(stdout="9c1e2d3\n"),
            }
        )
        reading = self.create_reading((START_OF_W3, CANCEL_OF_W3), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(
            branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/shop_w3",
                    milestone=None,
                    wave="shop_w3",
                    ended=True,
                    merged_pull_request=None,
                    merged_head=None,
                    head="9c1e2d3",
                    reached_forge=True,
                    worktree=None,
                    run_live=False,
                    locked=False,
                ),
            ),
        )

    def test_should_tell_a_cancelled_wave_branch_holding_a_commit_of_its_own_outside_the_forge(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"),
                W3_OUTSIDE_ITS_MILESTONE_BRANCH: ProcessAnswer(stdout="9c1e2d3\n"),
            }
        )
        reading = self.create_reading((START_OF_W3, CANCEL_OF_W3), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertFalse(branches[0].reached_forge)


class ReadWaveBranchesTest(ReadIntegrationBranchesTestCase):
    def test_should_tell_whether_the_wave_of_a_branch_has_ended(self):
        for entries, ended in [
            ((START_OF_W3,), False),
            ((START_OF_W3, CLOSE_OF_W3), True),
            ((START_OF_W3, CANCEL_OF_W3), True),
        ]:
            with self.subTest(entries=entries):
                # Arrange
                git = RecordingProcessRunner({W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n")})
                reading = self.create_reading(entries, {})

                # Act
                branches = read_integration_branches(git, reading)

                # Assert
                self.assertEqual(branches[0].ended, ended)

    def test_should_read_no_branch_of_a_wave_started_without_one(self):
        # Arrange
        git = RecordingProcessRunner()
        reading = self.create_reading((START_OF_W4_WITHOUT_BRANCH,), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(branches, ())


class ReadTheWorktreeOfABranchTest(ReadIntegrationBranchesTestCase):
    def test_should_tell_that_a_run_is_live_on_the_worktree_of_the_branch(self):
        # Arrange
        self.w3_worktree.mkdir(parents=True)
        self.record_run_on(self.w3_worktree)
        git = RecordingProcessRunner({W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n")})
        reading = self.create_reading((START_OF_W3, CLOSE_OF_W3), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertTrue(branches[0].run_live)

    def test_should_tell_that_git_lists_the_worktree_of_the_branch_locked(self):
        # Arrange
        self.w3_worktree.mkdir(parents=True)
        listing = (
            f"worktree {self.repository}\0HEAD 1a2b3c4\0branch refs/heads/main\0\0"
            f"worktree {self.w3_worktree}\0HEAD 9c1e2d3\0branch refs/heads/integration/shop_w3\0locked held\0\0"
        )
        git = RecordingProcessRunner(
            {W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"), WORKTREE_LISTING: ProcessAnswer(stdout=listing)}
        )
        reading = self.create_reading((START_OF_W3, CLOSE_OF_W3), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertTrue(branches[0].locked)

    def test_should_tell_no_lock_on_a_worktree_git_lists_unlocked(self):
        # Arrange
        self.w3_worktree.mkdir(parents=True)
        listing = (
            f"worktree {self.w3_worktree}\0HEAD 9c1e2d3\0branch refs/heads/integration/shop_w3\0\0"
            f"worktree {self.repository / 'other'}\0HEAD 1a2b3c4\0branch refs/heads/other\0locked held\0\0"
        )
        git = RecordingProcessRunner(
            {W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"), WORKTREE_LISTING: ProcessAnswer(stdout=listing)}
        )
        reading = self.create_reading((START_OF_W3, CLOSE_OF_W3), {})

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertFalse(branches[0].locked)


class ReadABranchItCannotReadTest(ReadIntegrationBranchesTestCase):
    def test_should_skip_the_branch_whose_facts_git_refuses_and_read_the_others(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                TIDES_HEAD: ProcessAnswer(stdout="5ff69cd\n"),
                TIDES_OUTSIDE_ITS_PULL_REQUEST: ProcessAnswer(exit_code=128, stderr="fatal: bad object 48537f8"),
                W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"),
            }
        )
        reading = self.create_reading(
            (CUT_OF_M4, CLOSE_OF_M4, START_OF_W3, CLOSE_OF_W3),
            {(str(self.repository), "integration/tides"): create_pull_request("merged")},
        )

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(branches[0].branch, "integration/shop_w3")

    def test_should_name_the_branch_it_skips_on_stderr(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                TIDES_HEAD: ProcessAnswer(stdout="5ff69cd\n"),
                TIDES_OUTSIDE_ITS_PULL_REQUEST: ProcessAnswer(exit_code=128, stderr="fatal: bad object 48537f8"),
            }
        )
        reading = self.create_reading(
            (CUT_OF_M4, CLOSE_OF_M4),
            {(str(self.repository), "integration/tides"): create_pull_request("merged")},
        )
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            read_integration_branches(git, reading)

        # Assert
        self.assertIn("brigade tick: the branch integration/tides of shop skipped: ", errors.getvalue())


COMPARE_NOT_FOUND = PullRequestCompareFailed(
    "integration/tides",
    CommandFailed(("gh", "api", "repos/{owner}/{repo}/compare/integration/tides...9c1e2d3"), 1, "Not Found (HTTP 404)"),
)
TIDES_ON_THE_FORGE = (
    "git",
    "ls-remote",
    "--quiet",
    "--exit-code",
    "--heads",
    "origin",
    "refs/heads/integration/tides",
)
CURRENTS_ON_THE_FORGE = (
    "git",
    "ls-remote",
    "--quiet",
    "--exit-code",
    "--heads",
    "origin",
    "refs/heads/integration/currents",
)
W3_OUTSIDE_MAIN = ("git", "rev-list", "9c1e2d3", "--not", "main")
BASE_OF_W3_GONE = LedgerEntry(
    instant=INSTANT, event=BranchBaseGone(project="shop", branch="integration/shop_w3", base="integration/tides")
)


class FailingPullRequestReaderDouble:
    def __init__(self, failure: Exception = COMPARE_NOT_FOUND):
        self.branches: list[str] = []
        self._failure = failure

    def __call__(self, repository: str, branch: str) -> PullRequestFacts | None:
        self.branches.append(branch)
        raise self._failure


class ReadABranchWhoseBaseTheForgeNoLongerHoldsTest(ReadIntegrationBranchesTestCase):
    def test_should_read_as_gone_the_base_of_the_pull_request_whose_compare_fails_not_the_base_of_the_wave(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"),
                TIDES_ON_THE_FORGE: ProcessAnswer(exit_code=2),
                W3_OUTSIDE_MAIN: ProcessAnswer(stdout="9c1e2d3\n"),
            }
        )
        reading = dataclasses.replace(
            self.create_reading((START_OF_W3, CLOSE_OF_W3), {}), read_pull_request=FailingPullRequestReaderDouble()
        )

        # Act
        branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(
            branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/shop_w3",
                    milestone=None,
                    wave="shop_w3",
                    ended=True,
                    merged_pull_request=None,
                    merged_head=None,
                    head="9c1e2d3",
                    reached_forge=False,
                    worktree=None,
                    run_live=False,
                    locked=False,
                    gone_base="integration/tides",
                ),
            ),
        )

    def test_should_skip_a_branch_whose_pull_request_it_cannot_read_while_the_forge_holds_its_base(self):
        # Arrange
        git = RecordingProcessRunner({W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n")})
        reading = dataclasses.replace(
            self.create_reading((START_OF_W3, CLOSE_OF_W3), {}), read_pull_request=FailingPullRequestReaderDouble()
        )

        # Act
        with contextlib.redirect_stderr(io.StringIO()):
            branches = read_integration_branches(git, reading)

        # Assert
        self.assertEqual(branches, ())

    def test_should_skip_a_branch_whose_pull_request_read_fails_short_of_its_compare(self):
        # Arrange
        git = RecordingProcessRunner(
            {W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"), CURRENTS_ON_THE_FORGE: ProcessAnswer(exit_code=2)}
        )
        failure = CommandFailed(("gh", "pr", "list"), 1, "HTTP 502")
        reading = dataclasses.replace(
            self.create_reading((START_OF_W3, CLOSE_OF_W3), {}),
            read_pull_request=FailingPullRequestReaderDouble(failure),
        )
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            read_integration_branches(git, reading)

        # Assert
        self.assertEqual(
            errors.getvalue(),
            "brigade tick: the branch integration/shop_w3 of shop skipped: gh pr list exited 1: HTTP 502\n",
        )
        self.assertEqual(self.unread, ["shop"])

    def test_should_read_no_more_the_pull_request_of_a_branch_whose_gone_base_the_ledger_records(self):
        # Arrange
        git = RecordingProcessRunner({W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n")})
        reader = FailingPullRequestReaderDouble()
        reading = dataclasses.replace(
            self.create_reading((START_OF_W3, CLOSE_OF_W3, BASE_OF_W3_GONE), {}), read_pull_request=reader
        )

        # Act
        read_integration_branches(git, reading)

        # Assert
        self.assertEqual(reader.branches, [])

    def test_should_check_the_reach_of_a_branch_whose_base_is_gone_against_the_main_branch(self):
        for outside, reached_forge in [("", True), ("9c1e2d3\n", False)]:
            with self.subTest(outside=outside):
                # Arrange
                git = RecordingProcessRunner(
                    {W3_HEAD: ProcessAnswer(stdout="9c1e2d3\n"), W3_OUTSIDE_MAIN: ProcessAnswer(stdout=outside)}
                )
                reading = self.create_reading((START_OF_W3, CLOSE_OF_W3, BASE_OF_W3_GONE), {})

                # Act
                branches = read_integration_branches(git, reading)

                # Assert
                self.assertEqual(branches[0].reached_forge, reached_forge)


class IntegrationBranchFactsTest(unittest.TestCase):
    def test_should_carry_its_facts_in_its_document(self):
        # Arrange
        facts = IntegrationBranchFacts(
            project="shop",
            branch="integration/tides",
            milestone="M4",
            wave=None,
            ended=True,
            merged_pull_request=90,
            merged_head="48537f8",
            head="5ff69cd",
            reached_forge=True,
            worktree="/srv/shop/.brigade/worktrees/integration-tides",
            run_live=False,
            locked=True,
        )

        # Act
        document = facts.to_document()

        # Assert
        self.assertEqual(
            document,
            {
                "project": "shop",
                "branch": "integration/tides",
                "milestone": "M4",
                "wave": None,
                "ended": True,
                "merged_pull_request": 90,
                "merged_head": "48537f8",
                "head": "5ff69cd",
                "reached_forge": True,
                "worktree": "/srv/shop/.brigade/worktrees/integration-tides",
                "run_live": False,
                "locked": True,
                "gone_base": None,
            },
        )
