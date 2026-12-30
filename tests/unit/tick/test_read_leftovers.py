import contextlib
import dataclasses
import io
import json
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.collecting.read_local_branches import LocalBranches
from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import CommandFailed
from brigade.tick.read_leftovers import LeftoverFacts, LeftoverReading, read_leftovers
from brigade.tick.read_unproposed_branches import UnproposedBranchFacts
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner

NOW = datetime(2026, 11, 14, 10, 0, tzinfo=UTC)
WORKTREE_LISTING = ("git", "worktree", "list", "--porcelain", "-z")
LOCAL_BRANCHES_LISTING = ("git", "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads")
SPROUT_HEAD = ("git", "rev-parse", "--verify", "--quiet", "refs/heads/feature/S7-sprout")
SPROUT_OUTSIDE_ITS_PULL_REQUEST = ("git", "rev-list", "c0ffee1", "--not", "c0ffee9", "--remotes")
SPROUT_OUTSIDE_ITS_PULL_REQUEST_AND_ITS_BASE = (
    "git",
    "rev-list",
    "c0ffee1",
    "--not",
    "c0ffee9",
    "origin/integration/tides",
    "--remotes",
)
SPROUT_OUTSIDE_THE_REMOTES = ("git", "rev-list", "c0ffee1", "--not", "--remotes")
SPROUT_FOUND_IN_ITS_PULL_REQUEST = ("git", "cherry", "c0ffee9", "c0ffee1")
SPROUT_FOUND_IN_ITS_BASE = ("git", "cherry", "origin/integration/tides", "c0ffee1")
BASE_ON_THE_FORGE = (
    "git",
    "ls-remote",
    "--quiet",
    "--exit-code",
    "--heads",
    "origin",
    "refs/heads/integration/tides",
)
FETCH_OF_THE_BASE = ("git", "fetch", "--quiet", "origin", "integration/tides")
GONE = 2
DETACHED_ON_A_REMOTE = (
    "git",
    "for-each-ref",
    "--count=1",
    "--contains",
    "d00d1e2",
    "--format=%(refname)",
    "refs/remotes",
)
BRANCHES_WITHIN_MAIN = (
    "git",
    "for-each-ref",
    "--merged",
    "origin/main",
    "--format=%(objectname) %(refname:lstrip=2)",
    "refs/heads",
)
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
LOCAL_CHANGES = ("git", "status", "--porcelain")
SPROUT_PULL_REQUEST_HEAD = ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "c0ffee9^{commit}")
BOTH_COMMITS_OF_THE_SPROUT = ProcessAnswer(stdout="c0ffee1\nc0ffee0\n")
STALE_SPROUT = {
    "branch": "feature/S7-sprout",
    "pull_requests": [{"number": 7, "state": "merged", "head_sha": "c0ffee9", "base": "integration/tides"}],
}
CLOSED_SPROUT = {
    "branch": "feature/S7-sprout",
    "pull_requests": [{"number": 7, "state": "closed", "head_sha": "c0ffee9", "base": "integration/tides"}],
}


class LocalBranchesReaderDouble:
    def __init__(self, stale: list[dict]):
        self._stale = stale

    def __call__(self, project: Entity) -> LocalBranches:
        return LocalBranches(stale=tuple(self._stale))


class FailingLocalBranchesReaderDouble:
    def __call__(self, project: Entity) -> LocalBranches:
        raise CommandFailed(("gh", "api", "graphql"), 1, "HTTP 502")


class ReadLeftoversTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.repository = self.root / "shop"
        self.sprout = self.repository / ".brigade" / "worktrees" / "S7"
        self.state_root = self.root / "state"
        self.unread: list[str] = []
        self.shop = Entity(
            name="shop",
            fields=(
                EntityField(name="PATH", value=str(self.repository)),
                EntityField(name="MAIN", value="main"),
                EntityField(name="FORGE", value="github"),
            ),
        )

    def create_reading(self, stale: list[dict], excluded: frozenset = frozenset()) -> LeftoverReading:
        return LeftoverReading(
            projects=(self.shop,),
            excluded_branches=excluded,
            state_root=self.state_root,
            is_alive=lambda run_directory: True,
            read_local_branches=LocalBranchesReaderDouble(stale),
            read_environment=lambda project, key: {},
            now=NOW,
            note_unread=self.unread.append,
        )

    def list_worktrees(self, *records: str) -> ProcessAnswer:
        return ProcessAnswer(stdout="\0\0".join(records) + "\0\0")

    def main_checkout_on(self, branch: str) -> str:
        return f"worktree {self.repository}\0HEAD a0a0a0a\0branch refs/heads/{branch}"


class ReadAStaleBranchTest(ReadLeftoversTestCase):
    def test_should_read_a_stale_branch_with_its_worktree(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(
                    self.main_checkout_on("main"),
                    f"worktree {self.sprout}\0HEAD c0ffee1\0branch refs/heads/feature/S7-sprout",
                ),
                LOCAL_BRANCHES_LISTING: ProcessAnswer(stdout="main\nfeature/S7-sprout\n"),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(
            leftovers,
            (
                LeftoverFacts(
                    project="shop",
                    branch="feature/S7-sprout",
                    worktree=str(self.sprout),
                    head="c0ffee1",
                    reached_forge=True,
                    run_live=False,
                    locked=False,
                    uncommitted=False,
                    main_checkout=False,
                ),
            ),
        )

    def test_should_tell_whether_every_commit_of_a_stale_branch_reached_the_forge(self):
        for case, answers, reached_forge in [
            ("within its pull request or a remote branch", {}, True),
            (
                "rewritten by a rebase before its pull request merged",
                {
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- c0ffee0\n- c0ffee1\n"),
                },
                True,
            ),
            (
                "one commit found in its pull request, the other in the branch it went into",
                {
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- c0ffee0\n+ c0ffee1\n"),
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST_AND_ITS_BASE: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_BASE: ProcessAnswer(stdout="+ c0ffee0\n- c0ffee1\n"),
                },
                True,
            ),
            (
                "a commit of its own",
                {
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- c0ffee0\n+ c0ffee1\n"),
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST_AND_ITS_BASE: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_BASE: ProcessAnswer(stdout="- c0ffee0\n+ c0ffee1\n"),
                },
                False,
            ),
            (
                "a merge commit of its own",
                {
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_PULL_REQUEST: ProcessAnswer(stdout="- c0ffee0\n"),
                    SPROUT_OUTSIDE_ITS_PULL_REQUEST_AND_ITS_BASE: BOTH_COMMITS_OF_THE_SPROUT,
                    SPROUT_FOUND_IN_ITS_BASE: ProcessAnswer(stdout="- c0ffee0\n"),
                },
                False,
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main")),
                        SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                        SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
                        **answers,
                    }
                )

                # Act
                leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

                # Assert
                self.assertEqual(leftovers[0].reached_forge, reached_forge)

    def test_should_fetch_the_base_only_of_a_merged_pull_request_whose_own_commits_leave_one_out(self):
        for case, stale, outside, fetched in [
            ("no commit left out", STALE_SPROUT, "", False),
            ("a commit left out of a merged pull request", STALE_SPROUT, "c0ffee1\n", True),
            (
                "a commit left out of a closed pull request",
                CLOSED_SPROUT,
                "c0ffee1\n",
                False,
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                git = RecordingProcessRunner(
                    {
                        WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main")),
                        SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                        SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
                        SPROUT_OUTSIDE_ITS_PULL_REQUEST: ProcessAnswer(stdout=outside),
                    }
                )

                # Act
                read_leftovers(git, self.create_reading([stale]))

                # Assert
                self.assertEqual(FETCH_OF_THE_BASE in git.list_argvs(), fetched)

    def test_should_judge_on_its_pull_requests_alone_a_stale_branch_whose_base_the_forge_no_longer_holds(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main")),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
                SPROUT_OUTSIDE_ITS_PULL_REQUEST: ProcessAnswer(stdout="c0ffee1\n"),
                BASE_ON_THE_FORGE: ProcessAnswer(exit_code=GONE),
                FETCH_OF_THE_BASE: ProcessAnswer(exit_code=128, stderr="fatal: couldn't find remote ref"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(leftovers[0].reached_forge, False)

    def test_should_read_the_guards_of_the_worktree_of_a_stale_branch(self):
        # Arrange
        run = self.state_root / "runs" / "20261114T100000Z-a1b2c3"
        run.mkdir(parents=True)
        (run / "run.json").write_text(json.dumps({"cwd": str(self.sprout)}), encoding="utf-8")
        self.sprout.mkdir(parents=True)
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(
                    self.main_checkout_on("main"),
                    f"worktree {self.sprout}\0HEAD c0ffee1\0branch refs/heads/feature/S7-sprout\0locked",
                ),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
                LOCAL_CHANGES: ProcessAnswer(stdout=" M brigade/tick/plan.py\n"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(
            leftovers,
            (
                LeftoverFacts(
                    project="shop",
                    branch="feature/S7-sprout",
                    worktree=str(self.sprout),
                    head="c0ffee1",
                    reached_forge=True,
                    run_live=True,
                    locked=True,
                    uncommitted=True,
                    main_checkout=False,
                ),
            ),
        )

    def test_should_read_a_stale_branch_the_main_checkout_holds(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("feature/S7-sprout")),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(leftovers[0].main_checkout, True)

    def test_should_read_a_worktree_holding_only_untracked_files_as_holding_uncommitted_changes(self):
        # Arrange
        self.sprout.mkdir(parents=True)
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(
                    self.main_checkout_on("main"),
                    f"worktree {self.sprout}\0HEAD c0ffee1\0branch refs/heads/feature/S7-sprout",
                ),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                LOCAL_CHANGES: ProcessAnswer(stdout="?? notes/draft.md\n"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(leftovers[0].uncommitted, True)

    def test_should_read_a_locked_worktree_whose_directory_is_gone_without_running_git_in_it(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(
                    self.main_checkout_on("main"),
                    f"worktree {self.sprout}\0HEAD c0ffee1\0branch refs/heads/feature/S7-sprout\0locked",
                ),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(stdout="c0ffee9\n"),
                LOCAL_CHANGES: ProcessAnswer(stdout=" M brigade/tick/plan.py\n"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(
            leftovers,
            (
                LeftoverFacts(
                    project="shop",
                    branch="feature/S7-sprout",
                    worktree=str(self.sprout),
                    head="c0ffee1",
                    reached_forge=True,
                    run_live=False,
                    locked=True,
                    uncommitted=False,
                    main_checkout=False,
                ),
            ),
        )

    def test_should_read_a_pull_request_head_the_clone_never_fetched_as_not_holding_the_branch_head(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main")),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_PULL_REQUEST_HEAD: ProcessAnswer(exit_code=1),
                BASE_ON_THE_FORGE: ProcessAnswer(exit_code=GONE),
                SPROUT_OUTSIDE_THE_REMOTES: ProcessAnswer(stdout="c0ffee1\n"),
                SPROUT_OUTSIDE_ITS_PULL_REQUEST: ProcessAnswer(exit_code=128, stderr="fatal: bad object c0ffee9"),
            }
        )

        # Act
        leftovers = read_leftovers(git, self.create_reading([STALE_SPROUT]))

        # Assert
        self.assertEqual(leftovers[0].reached_forge, False)

    def test_should_read_no_stale_branch_the_ledger_records_as_an_integration_branch(self):
        # Arrange
        git = RecordingProcessRunner({WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main"))})
        reading = self.create_reading([STALE_SPROUT], excluded=frozenset({("shop", "feature/S7-sprout")}))

        # Act
        leftovers = read_leftovers(git, reading)

        # Assert
        self.assertEqual(leftovers, ())


class ReadAStaleWorktreeTest(ReadLeftoversTestCase):
    def test_should_read_a_detached_worktree_without_a_live_run_as_a_worktree_alone(self):
        # Arrange
        detached = self.repository / ".brigade" / "worktrees" / "S8"
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(
                    self.main_checkout_on("main"), f"worktree {detached}\0HEAD d00d1e2\0detached"
                ),
                LOCAL_BRANCHES_LISTING: ProcessAnswer(stdout="main\n"),
                DETACHED_ON_A_REMOTE: ProcessAnswer(stdout="refs/remotes/origin/main\n"),
            }
        )
        reading = LeftoverReading(
            projects=(self.shop,),
            excluded_branches=frozenset(),
            state_root=self.state_root,
            is_alive=lambda run_directory: False,
            read_local_branches=LocalBranchesReaderDouble([]),
            read_environment=lambda project, key: {},
            now=NOW,
            note_unread=self.unread.append,
        )

        # Act
        leftovers = read_leftovers(git, reading)

        # Assert
        self.assertEqual(
            leftovers,
            (
                LeftoverFacts(
                    project="shop",
                    branch=None,
                    worktree=str(detached),
                    head="d00d1e2",
                    reached_forge=True,
                    run_live=False,
                    locked=False,
                    uncommitted=False,
                    main_checkout=False,
                ),
            ),
        )


class ReadABranchHeadingNoPullRequestTest(ReadLeftoversTestCase):
    def test_should_read_it_beside_the_stale_branches_once_the_main_branch_contains_it_and_it_stopped_moving(self):
        # Arrange
        git = RecordingProcessRunner(
            {
                WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main")),
                SPROUT_HEAD: ProcessAnswer(stdout="c0ffee1\n"),
                BRANCHES_WITHIN_MAIN: ProcessAnswer(stdout="d1d1d1d worktree-agent-d1\n"),
                REFLOG_OF_D1: ProcessAnswer(stdout="worktree-agent-d1@{2026-11-01T10:00:00+00:00}\n"),
            }
        )
        reading = dataclasses.replace(
            self.create_reading([]),
            read_local_branches=lambda project: LocalBranches(
                stale=(STALE_SPROUT,), unproposed=("worktree-agent-d1", "integration/tides")
            ),
        )

        # Act
        leftovers = read_leftovers(git, reading)

        # Assert
        self.assertEqual(
            leftovers[1:],
            (
                UnproposedBranchFacts(
                    project="shop",
                    branch="worktree-agent-d1",
                    head="d1d1d1d",
                    last_move=datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
                ),
            ),
        )


class ReadTheLeftoversOfAProjectItCannotReadTest(ReadLeftoversTestCase):
    def test_should_name_on_stderr_the_project_whose_leftovers_it_skips(self):
        # Arrange
        git = RecordingProcessRunner({WORKTREE_LISTING: self.list_worktrees(self.main_checkout_on("main"))})
        reading = LeftoverReading(
            projects=(self.shop,),
            excluded_branches=frozenset(),
            state_root=self.state_root,
            is_alive=lambda run_directory: False,
            read_local_branches=FailingLocalBranchesReaderDouble(),
            read_environment=lambda project, key: {},
            now=NOW,
            note_unread=self.unread.append,
        )
        errors = io.StringIO()

        # Act
        with contextlib.redirect_stderr(errors):
            leftovers = read_leftovers(git, reading)

        # Assert
        self.assertEqual(leftovers, ())
        self.assertRegex(errors.getvalue(), "^brigade tick: the leftovers of shop skipped: ")
        self.assertEqual(self.unread, ["shop"])


class LeftoverFactsTest(unittest.TestCase):
    def test_should_carry_its_facts_in_its_document(self):
        # Arrange
        facts = LeftoverFacts(
            project="shop",
            branch="feature/S7-sprout",
            worktree="/srv/shop/.brigade/worktrees/S7",
            head="c0ffee1",
            reached_forge=True,
            run_live=False,
            locked=True,
            uncommitted=False,
            main_checkout=False,
        )

        # Act
        document = facts.to_document()

        # Assert
        self.assertEqual(
            document,
            {
                "project": "shop",
                "branch": "feature/S7-sprout",
                "worktree": "/srv/shop/.brigade/worktrees/S7",
                "head": "c0ffee1",
                "reached_forge": True,
                "run_live": False,
                "locked": True,
                "uncommitted": False,
                "main_checkout": False,
            },
        )
