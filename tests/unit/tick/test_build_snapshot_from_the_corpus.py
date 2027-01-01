import contextlib
import dataclasses
import io
import json
import os
import shutil
import tempfile
import unittest
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from brigade.collecting.read_local_branches import LocalBranches
from brigade.corpus.read_entity import Entity, EntityField
from brigade.errors import BrigadeError, CommandFailed, PullRequestCompareFailed
from brigade.ledger.append_event import append_event
from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.milestone_branch_cut import MilestoneBranchCut
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_pr_described import MilestonePrDescribed
from brigade.ledger.milestone_pr_opened import MilestonePrOpened
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.run_finished import RunFinished
from brigade.ledger.task_branch_cut import TaskBranchCut
from brigade.ledger.task_parked import TaskParked
from brigade.ledger.task_preflighted import TaskPreflighted
from brigade.ledger.task_reported import TaskReported
from brigade.ledger.task_state import TaskState
from brigade.ledger.task_verdict import TaskVerdict
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_cancelled import WaveCancelled
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted
from brigade.orders.convert_order import Order
from brigade.orders.is_order_due import OrderFacts
from brigade.orders.live_order_run import LiveOrderRun
from brigade.runs.record_run_pid import record_run_pid
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration, Fallback, ReasoningRow, parse_configuration
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.system.reset_hour import ResetHour
from brigade.tick.actions import LaunchTask
from brigade.tick.build_snapshot import (
    BlockedRun,
    FallbackFacts,
    ForgeReaders,
    HandedOverRun,
    LiveRun,
    PreflightFailure,
    ProjectFacts,
    RateLimit,
    RecordedVerdict,
    Snapshot,
    StudyFacts,
    TaskAmendment,
    TaskFacts,
    UncutMilestone,
    WaveFacts,
    build_snapshot,
)
from brigade.tick.decide import decide
from brigade.tick.plan_to_merge import PlanToMerge
from brigade.tick.read_integration_branches import IntegrationBranchFacts
from brigade.tick.read_leftovers import LeftoverFacts
from brigade.tick.read_unproposed_branches import UnproposedBranchFacts
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.list_candidate_waves import CandidateWave
from brigade.waves.write_forge_account_record import write_forge_account_record
from tests.unit.commands.run_directories import FIRST_RUN, SECOND_RUN, create_run_record, create_run_result, write_run
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime
from tests.unit.ledger.create_run_finished import create_run_finished
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner
from tests.unit.registry_answers import create_registry_answers

MILESTONE_SHA = "abc123"
MAIN_SHA = "def456"
PULL_REQUEST_HEAD = "4f2a9c1"
DELIVERED_BY_THE_PULL_REQUEST = {"name": "DELIVERED_BY", "atoms": ["7"]}
FORGE_ENVIRONMENT = {"GH_TOKEN": "token-of-the-build-slot"}
PULL_REQUEST = PullRequestFacts(
    number=7,
    state="open",
    checks=(),
    review=None,
    behind=False,
    head=PULL_REQUEST_HEAD,
    base="integration/w1",
    updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
)
from brigade.system.run_process import ProcessRequest
from tests.unit.select_requests_opening_on import select_requests_opening_on


class AwawaAnswerWriterDouble:
    def answer_entities(self, root: Path, entity_type: str, entities: dict[str, list[dict]], *conditions: str) -> dict:
        filters = tuple(argument for condition in conditions for argument in ("--where", condition))
        status = {"entities": [{"type": entity_type, "name": name} for name in entities]}
        return {
            ("awawa", "status", entity_type, *filters, "--json", str(root)): ProcessAnswer(stdout=json.dumps(status)),
            **{
                ("awawa", "show", f"@{entity_type}.{name}", "--json", str(root)): ProcessAnswer(
                    stdout=json.dumps({"fields": fields})
                )
                for name, fields in entities.items()
            },
        }

    def describe_task(self, status: str, *after: str) -> list[dict]:
        return [
            {"name": "TITLE", "atoms": ["Task"]},
            {"name": "STATUS", "atoms": [status]},
            {"name": "TYPE", "atoms": ["feat"]},
            *({"name": "AFTER", "atoms": [f"@TASK.{task}"]} for task in after),
        ]

    def answer_no_incoming_refs(self, root: Path, *tasks: str) -> dict:
        return {
            ("awawa", "refs", f"@TASK.{task}", "--json", str(root)): ProcessAnswer(stdout=json.dumps({"incoming": []}))
            for task in tasks
        }


AWAWA_ANSWERS = AwawaAnswerWriterDouble()
TASK_IDENTITY = [{"name": "TITLE", "atoms": ["Task"]}, {"name": "TYPE", "atoms": ["feat"]}]


def answer_tree(ref: str, sha: str) -> dict:
    argv = ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    return {argv: ProcessAnswer(stdout=f"{sha}\n")}


def answer_main_of_the_forge(sha: str) -> dict:
    return {("git", "fetch", "--quiet", "origin", "main"): ProcessAnswer(), **answer_tree("origin/main", sha)}


def answer_unreadable_tree(ref: str) -> dict:
    argv = ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    return {argv: ProcessAnswer(exit_code=128, stderr="fatal: bad revision")}


def _read_forge_environment(project: Entity, slot: str) -> dict:
    return FORGE_ENVIRONMENT


def _refuse_no_recipe(runtime: Runtime, order: Order) -> None:
    return None


BRANCHES_WITHIN_MAIN = (
    "git",
    "for-each-ref",
    "--merged",
    "main",
    "--format=%(objectname) %(refname:lstrip=2)",
    "refs/heads",
)


def _list_no_local_branch(project: Entity) -> LocalBranches:
    return LocalBranches()


class PullRequestReaderDouble:
    def __init__(self):
        self.branches = []

    def __call__(self, repository: str, branch: str) -> PullRequestFacts:
        self.branches.append(branch)
        return PULL_REQUEST


class PullRequestReaderFailingOnOneWaveDouble(PullRequestReaderDouble):
    def __call__(self, repository: str, branch: str) -> PullRequestFacts:
        if branch == "feature/B1-task":
            raise CommandFailed(("gh", "pr", "list", "--head", branch), 1, "HTTP 502: Bad Gateway")
        return super().__call__(repository, branch)


class PullRequestReaderFailingTheCompareOnOneWaveDouble(PullRequestReaderDouble):
    def __call__(self, repository: str, branch: str) -> PullRequestFacts:
        if branch == "feature/B1-task":
            compare = ("gh", "api", "repos/{owner}/{repo}/compare/main...9c1e2d3")
            raise PullRequestCompareFailed("main", CommandFailed(compare, 1, "HTTP 502: Bad Gateway"))
        return super().__call__(repository, branch)


class BuildSnapshotTestCase(unittest.TestCase):
    def setUp(self):
        self.attic_fields = {}
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.paths = create_test_paths(self.root)
        self.repository = self.root / "shop"
        (self.repository / ".brigade" / "worktrees" / "B1").mkdir(parents=True)
        self.milestone_tree = self.paths.cache_root / "refs" / "shop" / MILESTONE_SHA
        self.milestone_tree.mkdir(parents=True)
        self.main_tree = self.paths.cache_root / "refs" / "shop" / MAIN_SHA
        self.main_tree.mkdir(parents=True)
        self.pull_request_tree = self.paths.cache_root / "refs" / "shop" / PULL_REQUEST_HEAD
        self.pull_request_tree.mkdir(parents=True)
        self.reader = PullRequestReaderDouble()
        self.shop_forge = "none"
        self.remote_answers = {}
        self.configuration = Configuration()
        self.silenced_projects = frozenset()

    def write_operational_corpus(self) -> None:
        self.paths.config_root.mkdir(parents=True)
        self.paths.schema_file.write_text("SCHEMA PROJECT\n")

    def record(self, minutes_ago: int, event) -> None:
        append_event(self.paths, FIXED_NOW - timedelta(minutes=minutes_ago), event)

    def create_runner(self) -> RecordingProcessRunner:
        config_root = self.paths.config_root
        return RecordingProcessRunner(
            {
                **create_registry_answers(
                    config_root,
                    {
                        "shop": {
                            "PATH": str(self.repository),
                            "SLOTS": "2",
                            "CHECK_RUNS": "none",
                            "MAIN": "main",
                            "FORGE": self.shop_forge,
                            "MERGE": "squash",
                        },
                        "depot": {"PATH": str(self.root / "depot"), "STATUS": "paused"},
                        "attic": {"PATH": str(self.root / "attic"), "MAIN": "trunk", **self.attic_fields},
                    },
                ),
                **AWAWA_ANSWERS.answer_entities(
                    config_root,
                    "POLICY",
                    {
                        "shop_policy": [
                            {"name": "PROJECT", "atoms": ["@PROJECT.shop"]},
                            {"name": "REVIEW", "atoms": ["approval"]},
                            {"name": "AUTO_MERGE", "atoms": ["none"]},
                            {"name": "REPAIR_ROUNDS", "atoms": ["3"]},
                        ]
                    },
                ),
                **AWAWA_ANSWERS.answer_entities(
                    config_root,
                    "STUDY",
                    {
                        "flakes": [
                            {"name": "SLOT", "atoms": ["explore"]},
                            {"name": "OUTPUT", "atoms": ['"flakes.md"']},
                            {"name": "ANSWER", "atoms": ["markdown"]},
                            {"name": "STATUS", "atoms": ["active"]},
                        ]
                    },
                ),
                **answer_tree("main", MAIN_SHA),
                **AWAWA_ANSWERS.answer_entities(
                    self.main_tree,
                    "TASK",
                    {
                        "B0": AWAWA_ANSWERS.describe_task("implemented"),
                        "B1": AWAWA_ANSWERS.describe_task("todo", "B0"),
                        "B2": TASK_IDENTITY,
                        "B3": [*TASK_IDENTITY, {"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}],
                        "B4": TASK_IDENTITY,
                        "B5": AWAWA_ANSWERS.describe_task("todo", "B0"),
                        "B6": AWAWA_ANSWERS.describe_task("draft"),
                    },
                ),
                **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B1", "B2", "B3", "B4", "B5"),
                **AWAWA_ANSWERS.answer_entities(
                    self.main_tree, "TASK", {"B0": AWAWA_ANSWERS.describe_task("implemented")}, "STATUS==implemented"
                ),
                **AWAWA_ANSWERS.answer_entities(self.main_tree, "MILESTONE", {}, "STATUS==active"),
                **answer_tree(PULL_REQUEST_HEAD, PULL_REQUEST_HEAD),
                **AWAWA_ANSWERS.answer_entities(
                    self.pull_request_tree,
                    "TASK",
                    {"B1": AWAWA_ANSWERS.describe_task("todo", "B0"), "B2": TASK_IDENTITY, "B4": TASK_IDENTITY},
                ),
                **answer_unreadable_tree("trunk"),
                **answer_main_of_the_forge(MAIN_SHA),
                ("git", "worktree", "list", "--porcelain", "-z"): ProcessAnswer(
                    stdout=f"worktree {self.repository}\0HEAD {MAIN_SHA}\0branch refs/heads/main\0\0"
                ),
                **AWAWA_ANSWERS.answer_entities(config_root, "ORDER", {}),
                **AWAWA_ANSWERS.answer_entities(config_root, "REQUEST", {}, "STATUS==planned"),
                **self.remote_answers,
            }
        )

    def build(
        self,
        read_local_branches: Callable[[Entity], LocalBranches] = _list_no_local_branch,
        find_recipe_refusal: Callable[[Runtime, Order], str | None] = _refuse_no_recipe,
    ) -> tuple[Snapshot, str]:
        self.runner = self.create_runner()
        runtime = create_test_runtime(self.paths, run_process=self.runner)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            snapshot = build_snapshot(
                runtime,
                self.configuration,
                ForgeReaders(self.reader, _read_forge_environment, read_local_branches, self.silenced_projects),
                find_recipe_refusal,
            )
        return snapshot, stderr.getvalue()


class BuildSnapshotWithoutCorpusTest(BuildSnapshotTestCase):
    def test_should_answer_an_empty_snapshot_before_brigade_init(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot, Snapshot(now=FIXED_NOW))


class BuildSnapshotOfARetiredSchemaTest(BuildSnapshotTestCase):
    def test_should_refuse_a_schema_declaring_a_retired_field(self):
        # Arrange
        self.paths.config_root.mkdir(parents=True)
        self.paths.schema_file.write_text("SCHEMA POLICY\n\tFIELD VERIFY_ROUNDS uint\n")

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            self.build()

        # Assert
        self.assertIn("POLICY.VERIFY_ROUNDS, now named POLICY.REPAIR_ROUNDS", str(refusal.exception))


class BuildSnapshotOfTheIntegrationBranchesTest(BuildSnapshotTestCase):
    def test_should_read_the_integration_branches_from_the_ledger_git_and_the_forge(self):
        # Arrange
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w0", project="shop", tasks=("B0",), branch="integration/w0"))
        self.record(30, WaveClosed(wave="w0"))
        self.remote_answers = {
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/w0"): ProcessAnswer(stdout="9c1e2d3\n")
        }

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.integration_branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/w0",
                    milestone=None,
                    wave="w0",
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

    def test_should_compare_a_wave_branch_of_a_closed_milestone_to_the_branch_of_that_milestone(self):
        # Arrange
        self.write_operational_corpus()
        self.record(90, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(60, WaveStarted(wave="w0", project="shop", tasks=("B3",), branch="integration/w0"))
        self.record(40, WaveClosed(wave="w0"))
        self.record(30, MilestoneClosed(project="shop", milestone="M4", pr=90))
        self.remote_answers = {
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/delivery"): ProcessAnswer(exit_code=1),
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/w0"): ProcessAnswer(stdout="9c1e2d3\n"),
            **answer_tree("integration/delivery", MILESTONE_SHA),
            **AWAWA_ANSWERS.answer_entities(
                self.milestone_tree, "TASK", {"B3": TASK_IDENTITY}, "MILESTONE==@MILESTONE.M4"
            ),
            ("git", "rev-list", "9c1e2d3", "--not", "main"): ProcessAnswer(stdout="9c1e2d3\n"),
        }

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.integration_branches,
            (
                IntegrationBranchFacts(
                    project="shop",
                    branch="integration/w0",
                    milestone=None,
                    wave="w0",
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

    def test_should_read_no_leftover_of_a_stale_branch_the_ledger_records_as_an_integration_branch(self):
        # Arrange
        self.write_operational_corpus()
        self.record(90, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(60, WaveStarted(wave="w0", project="shop", tasks=("B3",), branch="integration/w0"))
        self.record(40, WaveClosed(wave="w0"))
        self.record(30, MilestoneClosed(project="shop", milestone="M4", pr=90))
        self.remote_answers = {
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/delivery"): ProcessAnswer(exit_code=1),
            **answer_tree("integration/delivery", MILESTONE_SHA),
            **AWAWA_ANSWERS.answer_entities(
                self.milestone_tree, "TASK", {"B3": TASK_IDENTITY}, "MILESTONE==@MILESTONE.M4"
            ),
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/feature/B5-sprout"): ProcessAnswer(
                stdout="b5b5b5b\n"
            ),
            ("git", "rev-list", "b5b5b5b", "--not", "--remotes"): ProcessAnswer(stdout="b5b5b5b\n"),
            ("git", "rev-list", "b5b5b5b", "--not", "main", "--remotes"): ProcessAnswer(stdout="b5b5b5b\n"),
        }
        merged = [{"number": 7, "state": "merged", "head_sha": "c0ffee9", "base": "main"}]
        stale = (
            {"branch": "integration/delivery", "pull_requests": merged},
            {"branch": "integration/w0", "pull_requests": merged},
            {"branch": "feature/B5-sprout", "pull_requests": merged},
        )

        # Act
        snapshot, _ = self.build(
            read_local_branches=lambda project: LocalBranches(stale=stale if project.name == "shop" else ())
        )

        # Assert
        self.assertEqual(
            snapshot.leftovers,
            (
                LeftoverFacts(
                    project="shop",
                    branch="feature/B5-sprout",
                    worktree=None,
                    head="b5b5b5b",
                    reached_forge=False,
                    run_live=False,
                    locked=False,
                    uncommitted=False,
                    main_checkout=False,
                ),
            ),
        )


class BuildSnapshotOfThePlansToMergeTest(BuildSnapshotTestCase):
    def test_should_read_the_plan_of_a_request_the_main_branch_lacks(self):
        # Arrange
        self.write_operational_corpus()
        planned = [
            {"name": "PROJECT", "atoms": ["@PROJECT.shop"]},
            {"name": "STATUS", "atoms": ["planned"]},
            {"name": "MILESTONE", "atoms": ['"M9"']},
        ]
        self.remote_answers = {
            **AWAWA_ANSWERS.answer_entities(self.paths.config_root, "REQUEST", {"shop_r1": planned}, "STATUS==planned"),
            ("awawa", "show", "@MILESTONE.M9", "--json", str(self.main_tree)): ProcessAnswer(
                exit_code=1, stderr="@MILESTONE.M9 is not defined in the workspace"
            ),
        }

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.plans_to_merge,
            (PlanToMerge(project="shop", merge_command=f"git -C {self.repository} merge plan/shop_r1"),),
        )


class BuildSnapshotOfTheBranchesHeadingNoPullRequestTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.remote_answers = {
            BRANCHES_WITHIN_MAIN: ProcessAnswer(stdout="d1d1d1d worktree-agent-d1\ne2e2e2e integration/w0\n"),
        }

    def read_local_branches(self, project: Entity) -> LocalBranches:
        unproposed = {"shop": ("worktree-agent-d1", "integration/w0")}
        return LocalBranches(unproposed=unproposed.get(project.name, ()))

    def test_should_read_among_the_leftovers_the_one_the_ledger_records_for_no_wave(self):
        # Arrange
        self.record(60, WaveStarted(wave="w0", project="shop", tasks=("B3",), branch="integration/w0"))

        # Act
        snapshot, _ = self.build(read_local_branches=self.read_local_branches)

        # Assert
        self.assertEqual(
            snapshot.leftovers,
            (UnproposedBranchFacts(project="shop", branch="worktree-agent-d1", head="d1d1d1d", last_move=None),),
        )

    def test_should_read_the_undated_branches_the_ledger_records_signalled_and_no_signal_of_another_kind(self):
        # Arrange
        signalled = "undated_branch:shop:worktree-agent-d1:d1d1d1d"
        self.record(20, InboxRecorded(fingerprint=signalled, kind="undated_branch", project="shop"))
        self.record(10, InboxRecorded(fingerprint="stall:shop:w1:B1", kind="stall", project="shop"))

        # Act
        snapshot, _ = self.build(read_local_branches=self.read_local_branches)

        # Assert
        self.assertEqual(
            snapshot.signalled_undated_branches, frozenset({"undated_branch:shop:worktree-agent-d1:d1d1d1d"})
        )


class BuildSnapshotOfTheOpenWavesTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.shop_forge = "github"
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1", "B2", "B3", "B4")))
        self.record(50, TaskState(wave="w1", task="B1", state="running"))
        self.record(50, TaskState(wave="w1", task="B2", state="blocked:quota"))
        self.record(50, TaskState(wave="w1", task="B3", state="merged"))
        self.record(50, TaskState(wave="w1", task="B4", state="running"))
        self.record(2, create_run_finished("r1", wave="w1", task="B1", outcome="failed", error_class="rate_limit"))
        self.record(1, create_run_finished("r2", wave="w1", task="B2", outcome="failed", error_class="rate_limit"))
        self.record(20, ForgeAccountUnavailable(login="octo-builder", key="build"))

    def test_should_follow_each_task_of_the_wave_by_its_state(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks,
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    rate_limit=RateLimit(reset=None, client="claude-code"),
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    stopped_run="r2",
                    stopped_slot="build",
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                ),
            ),
        )

    def test_should_carry_the_reason_the_ledger_last_parked_a_task_on(self):
        # Arrange
        self.record(5, TaskParked(wave="w1", task="B4", reason="its run ended blocked", blockers=()))
        self.record(4, TaskParked(wave="w1", task="B4", reason="its pull request is closed", blockers=()))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[3].parked_reason, "its pull request is closed")

    def test_should_note_no_quota_stop_on_a_task_whose_run_was_resumed_since_it_hit_the_limit(self):
        # Arrange
        self.record(1, TaskState(wave="w1", task="B1", state="blocked:quota"))
        self.record(1, TaskState(wave="w1", task="B1", state="running", reason="resumed after the quota reset"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[0],
            TaskFacts(
                name="B1",
                branch="feature/B1-task",
                last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                after=("B0",),
                pull_request=PULL_REQUEST,
                worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                rate_limit=None,
            ),
        )

    def test_should_note_no_quota_stop_on_a_task_whose_run_was_resumed_on_the_fallback(self):
        # Arrange
        self.record(1, TaskState(wave="w1", task="B1", state="blocked:quota"))
        self.record(1, TaskState(wave="w1", task="B1", state="running", reason="resumed on the fallback client"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].tasks[0].rate_limit)

    def test_should_keep_the_quota_stop_of_a_task_whose_resume_the_ledger_does_not_record(self):
        # Arrange
        self.record(1, TaskState(wave="w1", task="B1", state="blocked:quota"))
        self.record(1, TaskState(wave="w1", task="B1", state="running"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[0],
            TaskFacts(
                name="B1",
                branch="feature/B1-task",
                last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                after=("B0",),
                pull_request=PULL_REQUEST,
                worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                rate_limit=RateLimit(reset=None, client="claude-code"),
            ),
        )

    def test_should_note_the_quota_stop_of_a_resumed_run_that_hit_the_limit_again(self):
        # Arrange
        self.record(1, TaskState(wave="w1", task="B1", state="blocked:quota"))
        self.record(1, TaskState(wave="w1", task="B1", state="running", reason="resumed after the quota reset"))
        self.record(0, create_run_finished("r1", wave="w1", task="B1", outcome="failed", error_class="rate_limit"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[0],
            TaskFacts(
                name="B1",
                branch="feature/B1-task",
                last_action=datetime(2026, 10, 19, 9, 0, tzinfo=UTC),
                after=("B0",),
                pull_request=PULL_REQUEST,
                worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                rate_limit=RateLimit(reset=None, client="claude-code"),
            ),
        )

    def test_should_name_the_last_run_naming_each_task_of_the_wave(self):
        # Arrange
        write_run(self.paths.state_root, create_run_record("20261013T080000Z-a00001", "w1", "B4"), None)
        write_run(self.paths.state_root, create_run_record("20261013T090000Z-a00002", "w1", "B4"), None)
        write_run(self.paths.state_root, create_run_record("20261013T100000Z-a00003", "w1", "B1"), None)
        write_run(self.paths.state_root, create_run_record("20261013T110000Z-a00004", "w4", "B4"), None)

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks,
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    rate_limit=RateLimit(reset=None, client="claude-code"),
                    last_run="20261013T100000Z-a00003",
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    stopped_run="r2",
                    stopped_slot="build",
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    last_run="20261013T090000Z-a00002",
                ),
            ),
        )

    def test_should_tell_that_the_worktree_of_a_task_holds_uncommitted_changes(self):
        # Arrange
        self.remote_answers = {
            ("git", "status", "--porcelain", "--untracked-files=no"): ProcessAnswer(stdout=" M brigade/cli.py\n")
        }

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks,
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    rate_limit=RateLimit(reset=None, client="claude-code"),
                    holds_uncommitted_changes=True,
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    stopped_run="r2",
                    stopped_slot="build",
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                ),
            ),
        )

    def test_should_tell_whether_the_entity_of_a_task_on_its_wave_branch_differs_from_the_head_of_its_pull_request(
        self,
    ):
        for case, fields_on_the_pull_request, expected in [
            ("unchanged", [*AWAWA_ANSWERS.describe_task("implemented", "B0"), DELIVERED_BY_THE_PULL_REQUEST], None),
            (
                "amended",
                [*AWAWA_ANSWERS.describe_task("implemented"), DELIVERED_BY_THE_PULL_REQUEST],
                TaskAmendment(
                    on_pull_request=Entity(
                        name="B1",
                        fields=(
                            EntityField(name="TITLE", value="Task"),
                            EntityField(name="STATUS", value="implemented"),
                            EntityField(name="TYPE", value="feat"),
                            EntityField(name="DELIVERED_BY", value="7"),
                        ),
                    ),
                    on_wave=Entity(
                        name="B1",
                        fields=(
                            EntityField(name="TITLE", value="Task"),
                            EntityField(name="STATUS", value="todo"),
                            EntityField(name="TYPE", value="feat"),
                            EntityField(name="AFTER", value="@TASK.B0"),
                        ),
                    ),
                ),
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.remote_answers = AWAWA_ANSWERS.answer_entities(
                    self.pull_request_tree, "TASK", {"B1": fields_on_the_pull_request}
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].amendment, expected)

    def test_should_read_no_amendment_on_a_pull_request_no_longer_open(self):
        # Arrange
        self.reader = lambda repository, branch: dataclasses.replace(PULL_REQUEST, state="merged")
        self.remote_answers = AWAWA_ANSWERS.answer_entities(
            self.pull_request_tree, "TASK", {"B1": AWAWA_ANSWERS.describe_task("todo")}
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].tasks[0].amendment)

    def test_should_describe_the_wave_from_its_branch_and_the_ledger(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        wave = snapshot.waves[0]
        self.assertEqual(wave.wave, "w1")
        self.assertEqual(wave.implemented, ("B0",))
        self.assertEqual(wave.forge_account_unavailable, True)

    def test_should_follow_no_wave_closed_or_cancelled(self):
        # Arrange
        self.record(40, WaveStarted(wave="w2", project="shop", tasks=("B9",)))
        self.record(30, WaveClosed(wave="w2", pr=31))
        self.record(40, WaveStarted(wave="w3", project="shop", tasks=("B10",)))
        self.record(30, WaveCancelled(wave="w3", reason="user"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves,
            (
                WaveFacts(
                    project="shop",
                    wave="w1",
                    base="main",
                    tasks=(
                        TaskFacts(
                            name="B1",
                            branch="feature/B1-task",
                            last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                            after=("B0",),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=f"{self.root}/shop/.brigade/worktrees/B1",
                            rate_limit=RateLimit(reset=None, client="claude-code"),
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B2",
                            branch="feature/B2-task",
                            last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run="r2",
                            stopped_slot="build",
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B3",
                            branch="feature/B3-task",
                            last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                            milestone="M4",
                            after=(),
                            blocked_by=(),
                            pull_request=None,
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B4",
                            branch="feature/B4-task",
                            last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                    ),
                    states={"B1": "running", "B2": "blocked:quota", "B3": "merged", "B4": "running"},
                    implemented=("B0",),
                    pause=None,
                    forge_account_unavailable=True,
                ),
            ),
        )

    def test_should_describe_a_project_on_the_github_forge(self):
        # Arrange
        self.shop_forge = "github"
        self.remote_answers = answer_main_of_the_forge(MAIN_SHA)

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1],
            ProjectFacts(
                name="shop",
                slots=2,
                awaits_check_runs=False,
                candidates=(CandidateWave(milestone=None, tasks=("B5",)),),
                merge="squash",
                review="approval",
                auto_merge="none",
                repair_rounds=3,
                on_github=True,
            ),
        )

    def test_should_fetch_the_main_branch_with_the_environment_of_the_forge_on_github(self):
        # Arrange
        self.shop_forge = "github"
        self.remote_answers = answer_main_of_the_forge(MAIN_SHA)

        # Act
        self.build()

        # Assert
        self.assertEqual(
            select_requests_opening_on(self.runner.requests, ("git", "fetch")),
            [
                ProcessRequest(
                    argv=("git", "fetch", "--quiet", "origin", "main"),
                    cwd=str(self.repository),
                    timeout_s=120.0,
                    environment=FORGE_ENVIRONMENT,
                )
            ],
        )

    def test_should_describe_each_readable_project_with_the_tasks_a_wave_may_take(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects,
            (
                ProjectFacts(name="depot", slots=4, merge="rebase", review="verdict", auto_merge="integration"),
                ProjectFacts(
                    name="shop",
                    slots=2,
                    awaits_check_runs=False,
                    candidates=(CandidateWave(milestone=None, tasks=("B5",)),),
                    merge="squash",
                    review="approval",
                    auto_merge="none",
                    repair_rounds=3,
                    on_github=True,
                ),
            ),
        )

    def test_should_carry_the_fallback_and_the_level_of_each_slot_of_a_project_once_a_fallback_is_configured(self):
        # Arrange
        self.configuration = Configuration(
            fallback=Fallback(client="vibe", reasoning={"standard": ReasoningRow(model="devstral", effort="high")})
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.fallback, FallbackFacts(client="vibe", levels=frozenset({"standard"})))
        self.assertEqual(
            snapshot.projects[0].levels,
            {
                "plan": "deep",
                "build": "standard",
                "review": "deep",
                "remediate": "standard",
                "rebase": "light",
                "report": "standard",
                "triage": "standard",
                "rules": "deep",
                "explore": "light",
            },
        )

    def test_should_carry_no_fallback_and_no_level_without_a_fallback_configured(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.fallback)
        self.assertEqual(snapshot.projects[0].levels, {})

    def test_should_carry_the_rate_limits_in_force_and_the_studies(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.rate_limits,
            (RateLimit(reset=None, client="claude-code"), RateLimit(reset=None, client="claude-code")),
        )
        self.assertEqual(
            snapshot.studies,
            (
                StudyFacts(name="flakes", slot="explore", every=None, status="active", last_started=None, parked=False),
                StudyFacts(name="triage", slot="triage", every="24h", status="active", last_started=None, parked=False),
                StudyFacts(
                    name="mine_transcripts",
                    slot="triage",
                    every="mon@09:00",
                    status="active",
                    last_started=None,
                    parked=False,
                ),
                StudyFacts(
                    name="corpus_lint_attic", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="corpus_fmt_attic", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="stale_branches_attic",
                    slot="none",
                    every="24h",
                    status="active",
                    last_started=None,
                    parked=False,
                ),
                StudyFacts(
                    name="worktrees_attic", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="corpus_lint_depot", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="corpus_fmt_depot", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="stale_branches_depot",
                    slot="none",
                    every="24h",
                    status="active",
                    last_started=None,
                    parked=False,
                ),
                StudyFacts(
                    name="worktrees_depot", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="corpus_lint_shop", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="corpus_fmt_shop", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
                StudyFacts(
                    name="stale_branches_shop",
                    slot="none",
                    every="24h",
                    status="active",
                    last_started=None,
                    parked=False,
                ),
                StudyFacts(
                    name="worktrees_shop", slot="none", every="24h", status="active", last_started=None, parked=False
                ),
            ),
        )

    def test_should_carry_no_rate_limit_whose_reset_has_passed(self):
        # Arrange
        self.record(120, create_run_finished("r9", outcome="failed", error_class="rate_limit"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.rate_limits,
            (RateLimit(reset=None, client="claude-code"), RateLimit(reset=None, client="claude-code")),
        )

    def test_should_note_no_rate_limit_on_a_merged_task_whose_last_run_hit_one(self):
        # Arrange
        self.record(3, create_run_finished("r3", wave="w1", task="B3", outcome="failed", error_class="rate_limit"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves,
            (
                WaveFacts(
                    project="shop",
                    wave="w1",
                    base="main",
                    tasks=(
                        TaskFacts(
                            name="B1",
                            branch="feature/B1-task",
                            last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                            after=("B0",),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=f"{self.root}/shop/.brigade/worktrees/B1",
                            rate_limit=RateLimit(reset=None, client="claude-code"),
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B2",
                            branch="feature/B2-task",
                            last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run="r2",
                            stopped_slot="build",
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B3",
                            branch="feature/B3-task",
                            last_action=datetime(2026, 10, 19, 8, 57, tzinfo=UTC),
                            milestone="M4",
                            after=(),
                            blocked_by=(),
                            pull_request=None,
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B4",
                            branch="feature/B4-task",
                            last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                    ),
                    states={"B1": "running", "B2": "blocked:quota", "B3": "merged", "B4": "running"},
                    implemented=("B0",),
                    pause=None,
                    forge_account_unavailable=True,
                ),
            ),
        )

    def test_should_clear_the_unavailable_forge_account_of_a_wave_resumed_from_it(self):
        # Arrange
        self.record(10, WaveResumed(wave="w1", reason="forge_account"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves,
            (
                WaveFacts(
                    project="shop",
                    wave="w1",
                    base="main",
                    tasks=(
                        TaskFacts(
                            name="B1",
                            branch="feature/B1-task",
                            last_action=datetime(2026, 10, 19, 8, 58, tzinfo=UTC),
                            after=("B0",),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=f"{self.root}/shop/.brigade/worktrees/B1",
                            rate_limit=RateLimit(reset=None, client="claude-code"),
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B2",
                            branch="feature/B2-task",
                            last_action=datetime(2026, 10, 19, 8, 59, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run="r2",
                            stopped_slot="build",
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B3",
                            branch="feature/B3-task",
                            last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                            milestone="M4",
                            after=(),
                            blocked_by=(),
                            pull_request=None,
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                        TaskFacts(
                            name="B4",
                            branch="feature/B4-task",
                            last_action=datetime(2026, 10, 19, 8, 10, tzinfo=UTC),
                            after=(),
                            blocked_by=(),
                            pull_request=PullRequestFacts(
                                number=7,
                                state="open",
                                checks=(),
                                review=None,
                                behind=False,
                                head="4f2a9c1",
                                base="integration/w1",
                                updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            ),
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                    ),
                    states={"B1": "running", "B2": "blocked:quota", "B3": "merged", "B4": "running"},
                    implemented=("B0",),
                    pause=None,
                    forge_account_unavailable=False,
                ),
            ),
        )

    def test_should_read_the_pull_request_of_a_retitled_task_by_the_branch_it_was_first_cut_on(self):
        # Arrange
        self.record(55, TaskBranchCut(project="shop", task="B1", branch="feature/B1-first-title"))

        # Act
        self.build()

        # Assert
        self.assertEqual(self.reader.branches, ["feature/B1-first-title", "feature/B2-task", "feature/B4-task"])

    def test_should_read_no_pull_request_of_a_settled_task_whose_worktree_is_gone(self):
        # Act
        self.build()

        # Assert
        self.assertEqual(self.reader.branches, ["feature/B1-task", "feature/B2-task", "feature/B4-task"])

    def test_should_count_the_live_build_runs_of_the_project(self):
        # Arrange
        live_run = {**create_run_record(FIRST_RUN, "w1", "B1"), "project": "shop", "worktree": "/srv/shop/B1"}
        record_run_pid(write_run(self.paths.state_root, live_run, None), os.getpid())

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1].live_runs,
            (LiveRun(run=FIRST_RUN, slot="build", worktree="/srv/shop/B1", wave="w1", task="B1"),),
        )

    def test_should_leave_out_the_finished_runs_and_the_runs_of_no_project(self):
        # Arrange
        finished_run = {**create_run_record(FIRST_RUN, "w1", "B1"), "project": "shop"}
        write_run(self.paths.state_root, finished_run, create_run_result(FIRST_RUN, "done", "2026-10-19T08:00:00Z"))
        record_run_pid(self.paths.state_root / "runs" / FIRST_RUN, os.getpid())
        run_of_no_project = create_run_record(SECOND_RUN, None, None)
        record_run_pid(write_run(self.paths.state_root, run_of_no_project, None), os.getpid())

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects,
            (
                ProjectFacts(
                    name="depot",
                    slots=4,
                    live_runs=(),
                    awaits_check_runs=True,
                    wave_start="auto",
                    candidates=(),
                    merge="rebase",
                    review="verdict",
                    auto_merge="integration",
                    repair_rounds=2,
                    on_github=False,
                ),
                ProjectFacts(
                    name="shop",
                    slots=2,
                    live_runs=(),
                    awaits_check_runs=False,
                    wave_start="auto",
                    candidates=(CandidateWave(milestone=None, tasks=("B5",)),),
                    merge="squash",
                    review="approval",
                    auto_merge="none",
                    repair_rounds=3,
                    on_github=True,
                ),
            ),
        )

    def test_should_skip_a_wave_whose_pull_request_the_forge_refuses_to_read_and_follow_the_others(self):
        # Arrange
        self.reader = PullRequestReaderFailingOnOneWaveDouble()

        # Act
        snapshot, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines()[1],
            "brigade tick: the wave w1 skipped: gh pr list --head feature/B1-task exited 1: HTTP 502: Bad Gateway",
        )
        self.assertEqual(
            snapshot.waves,
            (),
        )

    def test_should_skip_a_wave_whose_pull_request_the_forge_cannot_compare_to_its_base_and_follow_the_others(self):
        # Arrange
        self.reader = PullRequestReaderFailingTheCompareOnOneWaveDouble()

        # Act
        snapshot, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines()[1],
            "brigade tick: the wave w1 skipped: gh api repos/{owner}/{repo}/compare/main...9c1e2d3 exited 1:"
            " HTTP 502: Bad Gateway",
        )
        self.assertEqual(
            snapshot.waves,
            (),
        )

    def test_should_skip_a_project_whose_corpus_mode_is_none_and_name_the_mode(self):
        # Arrange
        self.attic_fields = {"MODE": "none"}

        # Act
        _, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines(),
            [
                "brigade tick: the project attic skipped: @PROJECT.attic is in MODE none, which brigade does not deliver yet"
            ],
        )

    def test_should_skip_a_project_whose_tree_cannot_be_read(self):
        # Act
        _, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines(),
            [
                (
                    "brigade tick: the project attic skipped: git rev-parse --verify --quiet --end-of-options"
                    " trunk^{commit} exited 128: fatal: bad revision"
                ),
            ],
        )


def _refuse_the_pull_requests(repository: str, branch: str) -> PullRequestFacts:
    raise CommandFailed(("gh", "pr", "list", "--head", branch), 1, "HTTP 502: Bad Gateway")


def _refuse_the_local_branches_of_shop(project: Entity) -> LocalBranches:
    if project.name == "shop":
        raise CommandFailed(("gh", "api", "graphql"), 1, "HTTP 502: Bad Gateway")
    return LocalBranches()


class BuildSnapshotOfAProjectItReadsInPartTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.shop_forge = "github"
        self.write_operational_corpus()

    def test_should_read_whole_every_project_it_skips_nothing_of(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.projects_read_whole, frozenset({"depot", "shop"}))

    def test_should_not_read_whole_the_project_of_a_wave_a_milestone_or_a_branch_it_skips(self):
        # Arrange
        cut = MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None)
        started = WaveStarted(wave="w0", project="shop", tasks=("B1",))
        for case, events, head_of_the_branch in [
            ("the wave w0 skipped", (started, TaskState(wave="w0", task="B1", state="running")), ProcessAnswer()),
            (
                "the milestone M4 of shop skipped",
                (cut, MilestonePrOpened(project="shop", milestone="M4", pr=90, login=None)),
                ProcessAnswer(exit_code=1),
            ),
            (
                "the branch integration/delivery of shop skipped",
                (cut, MilestoneClosed(project="shop", milestone="M4", pr=90)),
                ProcessAnswer(stdout="9c1e2d3\n"),
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.reader = _refuse_the_pull_requests
                self.remote_answers = {
                    ("git", "rev-parse", "--verify", "--quiet", "refs/heads/integration/delivery"): head_of_the_branch
                }
                for event in events:
                    self.record(60, event)

                # Act
                snapshot, stderr = self.build()

                # Assert
                self.assertEqual(snapshot.projects_read_whole, frozenset({"depot"}))
                self.assertEqual(stderr.count(" skipped: "), 2)
                self.assertIn(f"brigade tick: {case}: ", stderr)

    def test_should_not_read_whole_the_project_whose_leftovers_it_skips(self):
        # Act
        snapshot, _ = self.build(read_local_branches=_refuse_the_local_branches_of_shop)

        # Assert
        self.assertEqual(snapshot.projects_read_whole, frozenset({"depot"}))


class BuildSnapshotOfAProjectItSkipsTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.remote_answers = AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B1")

    def test_should_follow_no_wave_of_the_project_it_skips_and_the_waves_of_the_others(self):
        # Arrange
        self.record(60, WaveStarted(wave="attic_w1", project="attic", tasks=("A1",)))
        self.record(60, WaveStarted(wave="w4", project="shop", tasks=("B1",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(len(snapshot.waves), 1)
        self.assertEqual(snapshot.waves[0].wave, "w4")

    def test_should_follow_no_milestone_of_the_project_it_skips(self):
        # Arrange
        self.record(60, MilestoneBranchCut(project="attic", milestone="M2", branch="integration/attic", login=None))
        self.record(50, MilestonePrOpened(project="attic", milestone="M2", pr=12, login=None))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.milestones, ())

    def test_should_read_no_integration_branch_of_the_project_it_skips(self):
        # Arrange
        self.record(60, MilestoneBranchCut(project="attic", milestone="M2", branch="integration/attic", login=None))
        self.record(50, MilestoneClosed(project="attic", milestone="M2", pr=12))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.integration_branches, ())


def describe_task_of_milestone(status: str, milestone: str) -> list[dict]:
    return [{"name": "STATUS", "atoms": [status]}, {"name": "MILESTONE", "atoms": [f"@MILESTONE.{milestone}"]}]


def describe_milestone(title: str) -> list[dict]:
    return [{"name": "TITLE", "atoms": [json.dumps(title)]}, {"name": "STATUS", "atoms": ["active"]}]


class BuildSnapshotOfTheUncutMilestonesTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.remote_answers = {
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree,
                "TASK",
                {
                    "B0": AWAWA_ANSWERS.describe_task("implemented"),
                    "B5": describe_task_of_milestone("todo", "M6"),
                    "B8": describe_task_of_milestone("implemented", "M8"),
                    "B9": describe_task_of_milestone("draft", "M9"),
                    "B10": describe_task_of_milestone("todo", "M4"),
                    "B11": describe_task_of_milestone("todo", "M5"),
                },
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree,
                "MILESTONE",
                {
                    "M4": describe_milestone("Delivery"),
                    "M6": describe_milestone("Hardening"),
                    "M8": describe_milestone("Cart & checkout"),
                    "M9": describe_milestone("Payments"),
                },
                "STATUS==active",
            ),
            **AWAWA_ANSWERS.answer_entities(self.main_tree, "MILESTONE", {}, "STATUS==reached"),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree, "TASK", {"B10": describe_task_of_milestone("todo", "M4")}, "MILESTONE==@MILESTONE.M4"
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B5", "B10", "B11"),
            **answer_tree("integration/delivery", MAIN_SHA),
        }

    def test_should_list_each_active_milestone_no_cut_records_with_the_open_waves_and_the_todo_tasks_naming_it(self):
        # Arrange
        self.record(60, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(50, WaveStarted(wave="w4", project="shop", tasks=("B8",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1].uncut_milestones,
            (
                UncutMilestone(milestone="M6", branch="integration/hardening", open_waves=(), todo=("B5",)),
                UncutMilestone(milestone="M8", branch="integration/cart-checkout", open_waves=("w4",), todo=()),
                UncutMilestone(milestone="M9", branch="integration/payments", open_waves=(), todo=()),
            ),
        )

    def test_should_name_no_closed_wave_among_the_waves_of_an_uncut_milestone(self):
        # Arrange
        self.record(60, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(50, WaveStarted(wave="w4", project="shop", tasks=("B8",)))
        self.record(40, WaveClosed(wave="w4"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1].uncut_milestones[1],
            UncutMilestone(milestone="M8", branch="integration/cart-checkout", open_waves=(), todo=()),
        )

    def test_should_name_no_wave_of_another_project_among_the_waves_of_an_uncut_milestone(self):
        # Arrange
        self.record(60, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(50, WaveStarted(wave="w5", project="attic", tasks=("B8",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1].uncut_milestones[1],
            UncutMilestone(milestone="M8", branch="integration/cart-checkout", open_waves=(), todo=()),
        )


class BuildSnapshotOfTheTasksOfAReachedMilestoneTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.remote_answers = {
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree,
                "TASK",
                {
                    "B5": describe_task_of_milestone("todo", "M6"),
                    "B11": describe_task_of_milestone("todo", "M5"),
                    "B12": describe_task_of_milestone("draft", "M5"),
                    "B13": describe_task_of_milestone("implemented", "M5"),
                    "B14": describe_task_of_milestone("todo", "M7"),
                },
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree, "MILESTONE", {"M6": describe_milestone("Hardening")}, "STATUS==active"
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree, "MILESTONE", {"M5": describe_milestone("Payments")}, "STATUS==reached"
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B5", "B11", "B14"),
        }

    def test_should_name_on_stderr_each_draft_or_todo_task_of_a_reached_milestone_and_no_other_task(self):
        # Act
        _, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines(),
            [
                (
                    "brigade tick: the project attic skipped: git rev-parse --verify --quiet --end-of-options"
                    " trunk^{commit} exited 128: fatal: bad revision"
                ),
                "brigade tick: @TASK.B11 is served never: its milestone @MILESTONE.M5 is reached",
                "brigade tick: @TASK.B12 is served never: its milestone @MILESTONE.M5 is reached",
            ],
        )

    def test_should_start_no_wave_holding_a_task_of_a_reached_milestone(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.projects[1].candidates, (CandidateWave(milestone="M6", tasks=("B5",)),))


def describe_milestone_after(title: str, after: str) -> list[dict]:
    return [*describe_milestone(title), {"name": "AFTER", "atoms": [f"@MILESTONE.{after}"]}]


class BuildSnapshotOfTheMilestonesOrderedByTheirAfterTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        tasks = {
            "B5": describe_task_of_milestone("todo", "M6"),
            "B11": describe_task_of_milestone("todo", "M7"),
            "B12": describe_task_of_milestone("todo", "M9"),
            "B13": describe_task_of_milestone("todo", "M10"),
            "B14": describe_task_of_milestone("todo", "M11"),
            "B15": describe_task_of_milestone("todo", "M8"),
        }
        self.remote_answers = {
            **AWAWA_ANSWERS.answer_entities(self.main_tree, "TASK", tasks),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree,
                "MILESTONE",
                {
                    "M6": describe_milestone_after("Hardening", "M5"),
                    "M7": describe_milestone_after("Recipes", "M8"),
                    "M8": describe_milestone("Inbox"),
                    "M10": describe_milestone_after("Tides", "M11"),
                    "M11": describe_milestone_after("Currents", "M10"),
                },
                "STATUS==active",
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree, "MILESTONE", {"M5": describe_milestone("Payments")}, "STATUS==reached"
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree, "MILESTONE", {"M9": describe_milestone_after("Post-MVP", "M5")}, "STATUS==planned"
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B5", "B11", "B12", "B13", "B14", "B15"),
        }

    def test_should_start_no_wave_of_an_active_milestone_whose_after_is_not_reached(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertNotIn(CandidateWave(milestone="M7", tasks=("B11",)), snapshot.projects[1].candidates)

    def test_should_cut_no_branch_of_an_active_milestone_whose_after_is_not_reached(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertNotIn(
            UncutMilestone(milestone="M7", branch="integration/recipes", open_waves=(), todo=("B11",)),
            snapshot.projects[1].uncut_milestones,
        )

    def test_should_name_on_stderr_each_active_milestone_whose_after_is_not_reached_a_cycle_included(self):
        # Act
        _, stderr = self.build()

        # Assert
        self.assertEqual(
            stderr.splitlines(),
            [
                (
                    "brigade tick: the project attic skipped: git rev-parse --verify --quiet --end-of-options"
                    " trunk^{commit} exited 128: fatal: bad revision"
                ),
                "brigade tick: @MILESTONE.M7 is not served until its AFTER is reached: @MILESTONE.M8",
                "brigade tick: @MILESTONE.M10 is not served until its AFTER is reached: @MILESTONE.M11",
                "brigade tick: @MILESTONE.M11 is not served until its AFTER is reached: @MILESTONE.M10",
            ],
        )

    def test_should_start_a_wave_of_an_active_milestone_whose_after_is_reached(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIn(CandidateWave(milestone="M6", tasks=("B5",)), snapshot.projects[1].candidates)

    def test_should_start_a_wave_of_an_active_milestone_with_no_after(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIn(CandidateWave(milestone="M8", tasks=("B15",)), snapshot.projects[1].candidates)

    def test_should_start_no_wave_of_a_planned_milestone_whose_after_is_reached(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertNotIn(CandidateWave(milestone="M9", tasks=("B12",)), snapshot.projects[1].candidates)

    def test_should_start_no_wave_of_the_milestones_of_a_cycle_of_after(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.projects[1].candidates,
            (CandidateWave(milestone="M6", tasks=("B5",)), CandidateWave(milestone="M8", tasks=("B15",))),
        )


class PlanOfAnOpenWaveOfAMilestoneWhoseAfterIsNotReachedTest(BuildSnapshotTestCase):
    def test_should_launch_the_queued_task_of_the_open_wave_until_the_wave_closes(self):
        # Arrange
        self.write_operational_corpus()
        self.shop_forge = "github"
        of_milestone = [{"name": "MILESTONE", "atoms": ["@MILESTONE.M7"]}]
        queued = [*AWAWA_ANSWERS.describe_task("todo"), *of_milestone]
        self.remote_answers = {
            **AWAWA_ANSWERS.answer_entities(self.main_tree, "TASK", {"B11": queued}),
            **AWAWA_ANSWERS.answer_entities(
                self.main_tree,
                "MILESTONE",
                {"M7": describe_milestone_after("Recipes", "M8"), "M8": describe_milestone("Inbox")},
                "STATUS==active",
            ),
            **AWAWA_ANSWERS.answer_entities(self.main_tree, "MILESTONE", {}, "STATUS==reached"),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B11"),
            **answer_tree("origin/integration/recipes", MILESTONE_SHA),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {"B11": queued}),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {"B11": queued}, "MILESTONE==@MILESTONE.M7"),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.milestone_tree, "B11"),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {}, "STATUS==implemented"),
        }
        self.record(70, MilestoneBranchCut(project="shop", milestone="M7", branch="integration/recipes", login=None))
        self.record(60, WaveStarted(wave="w2", project="shop", tasks=("B11",)))
        snapshot, _ = self.build()

        # Act
        actions = decide(snapshot)

        # Assert
        self.assertIn(
            LaunchTask(
                project="shop",
                wave="w2",
                branch="integration/recipes",
                task="B11",
                task_branch="feature/B11-task",
                pull_request_checks=None,
            ),
            actions,
        )


class BuildSnapshotOfAWaveWhoseTaskCarriesNoTypeTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        untyped_task = {"fields": [{"name": "TITLE", "atoms": ["Task"]}]}
        self.remote_answers = {
            ("awawa", "show", "@TASK.B2", "--json", str(self.main_tree)): ProcessAnswer(stdout=json.dumps(untyped_task))
        }
        self.record(60, WaveStarted(wave="w5", project="shop", tasks=("B2",)))

    def test_should_skip_the_wave_naming_the_task_that_carries_no_type_to_name_its_branch(self):
        # Act
        snapshot, stderr = self.build()

        # Assert
        self.assertIn(
            "brigade tick: the wave w5 skipped: @TASK.B2 carries no TYPE to name its branch", stderr.splitlines()
        )
        self.assertEqual(snapshot.waves, ())


def create_review_run_finished(run: str, task: str, error_class: str | None = None) -> RunFinished:
    return dataclasses.replace(
        create_run_finished(run, procedure="review-pr", wave="w1", task=task, error_class=error_class), slot="review"
    )


def create_verdict(task: str, head: str, verdict: str) -> TaskVerdict:
    return TaskVerdict(project="shop", wave="w1", task=task, pr=7, head=head, verdict=verdict, findings=(), login=None)


def create_preflight(task: str) -> TaskPreflighted:
    return TaskPreflighted(project="shop", wave="w1", task=task, pr=7, head="4f2a9c1", checks=())


class BuildSnapshotOfTheBaseOfTheTasksOfAWaveTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()

    def test_should_take_the_branch_of_the_milestone_as_the_base_of_the_tasks_of_a_wave(self):
        # Arrange
        self.remote_answers = {
            **answer_tree("integration/tides", MILESTONE_SHA),
            **AWAWA_ANSWERS.answer_entities(
                self.milestone_tree,
                "TASK",
                {"B3": [*TASK_IDENTITY, {"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}]},
            ),
            **AWAWA_ANSWERS.answer_entities(
                self.milestone_tree,
                "TASK",
                {"B3": [*TASK_IDENTITY, {"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}]},
                "MILESTONE==@MILESTONE.M4",
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.milestone_tree, "B3"),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {}, "STATUS==implemented"),
        }
        self.record(70, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/tides", login=None))
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B3",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].base, "integration/tides")

    def test_should_take_the_main_branch_of_the_project_as_the_base_of_the_tasks_naming_no_milestone(self):
        # Arrange
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B2",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].base, "main")


class PlanOfAWaveWaitingOnATaskImplementedOnTheForgeTest(BuildSnapshotTestCase):
    def test_should_launch_a_task_whose_after_is_implemented_at_the_branch_of_its_milestone_on_the_forge(self):
        # Arrange
        self.write_operational_corpus()
        self.shop_forge = "github"
        local_tree = self.paths.cache_root / "refs" / "shop" / "1oca1"
        local_tree.mkdir(parents=True)
        of_milestone = [{"name": "MILESTONE", "atoms": ["@MILESTONE.M4"]}]
        waiting = [*AWAWA_ANSWERS.describe_task("todo", "B2"), *of_milestone]
        implemented = [*AWAWA_ANSWERS.describe_task("implemented"), *of_milestone]
        not_yet_implemented = [*AWAWA_ANSWERS.describe_task("todo"), *of_milestone]
        self.remote_answers = {
            **answer_main_of_the_forge(MAIN_SHA),
            **answer_tree("integration/tides", "1oca1"),
            **AWAWA_ANSWERS.answer_entities(local_tree, "TASK", {"B2": not_yet_implemented, "B3": waiting}),
            **AWAWA_ANSWERS.answer_entities(
                local_tree, "TASK", {"B2": not_yet_implemented, "B3": waiting}, "MILESTONE==@MILESTONE.M4"
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(local_tree, "B3"),
            **AWAWA_ANSWERS.answer_entities(local_tree, "TASK", {}, "STATUS==implemented"),
            **answer_tree("origin/integration/tides", MILESTONE_SHA),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {"B2": implemented, "B3": waiting}),
            **AWAWA_ANSWERS.answer_entities(
                self.milestone_tree, "TASK", {"B2": implemented, "B3": waiting}, "MILESTONE==@MILESTONE.M4"
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.milestone_tree, "B3"),
            **AWAWA_ANSWERS.answer_entities(self.milestone_tree, "TASK", {"B2": implemented}, "STATUS==implemented"),
        }
        self.record(70, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/tides", login=None))
        self.record(60, WaveStarted(wave="w2", project="shop", tasks=("B3",)))
        snapshot, _ = self.build()

        # Act
        actions = decide(snapshot)

        # Assert
        self.assertIn(
            LaunchTask(
                project="shop",
                wave="w2",
                branch="integration/tides",
                task="B3",
                task_branch="feature/B3-task",
                pull_request_checks=None,
            ),
            actions,
        )


class BuildSnapshotOfAWaveStartedAfterTheForgeAccountBecameUnavailableTest(BuildSnapshotTestCase):
    def test_should_mark_the_forge_account_of_the_wave_unavailable(self):
        # Arrange
        self.write_operational_corpus()
        self.record(90, ForgeAccountUnavailable(login="octo-builder", key="build"))
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves,
            (
                WaveFacts(
                    project="shop",
                    wave="w1",
                    base="main",
                    tasks=(
                        TaskFacts(
                            name="B1",
                            branch="feature/B1-task",
                            last_action=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                            after=("B0",),
                            blocked_by=(),
                            pull_request=None,
                            worktree=None,
                            rate_limit=None,
                            stopped_run=None,
                            opened_pull_request=None,
                            preflighted_head=None,
                            verdict=None,
                            reviewed_head=None,
                            preflight_failures=(),
                            repair_rounds=0,
                            holds_uncommitted_changes=False,
                            last_run=None,
                        ),
                    ),
                    states={},
                    implemented=("B0",),
                    pause=None,
                    forge_account_unavailable=True,
                ),
            ),
        )

    def test_should_read_the_forge_account_available_once_it_answered_a_tick(self):
        # Arrange
        self.write_operational_corpus()
        self.record(90, ForgeAccountUnavailable(login="octo-builder", key="build"))
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))
        write_forge_account_record(self.paths.forge_account_file, ForgeAccountRecord(unavailabilities_answered=1))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].forge_account_unavailable, False)

    def test_should_skip_a_project_whose_forge_account_does_not_answer(self):
        # Arrange
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))
        self.silenced_projects = frozenset({"shop"})

        # Act
        snapshot, stderr = self.build()

        # Assert
        self.assertEqual(len(snapshot.projects), 1)
        self.assertEqual(snapshot.projects[0].name, "depot")
        self.assertEqual(snapshot.waves, ())
        self.assertIn(
            "brigade tick: the project shop skipped: the login of its forge account does not answer\n", stderr
        )

    def test_should_read_the_forge_account_available_once_another_wave_was_resumed_from_it(self):
        # Arrange
        self.write_operational_corpus()
        self.record(90, ForgeAccountUnavailable(login="octo-builder", key="build"))
        self.record(70, WaveResumed(wave="w0", reason="forge_account"))
        self.record(60, WaveStarted(wave="w1", project="shop", branch="integration/w1", tasks=("B1",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].forge_account_unavailable, False)


LOGIN_EXPIRED = "authentication"


class BuildSnapshotOfAWaveWhoseRunLostTheClientLoginTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))
        self.record(50, TaskState(wave="w1", task="B1", state="running"))
        self.record(30, create_run_finished("r1", wave="w1", task="B1", outcome="failed", error_class=LOGIN_EXPIRED))

    def test_should_mark_lost_the_client_login_of_the_wave_of_a_run_that_failed_to_authenticate(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].client_login_lost, True)

    def test_should_keep_the_client_login_of_another_wave(self):
        # Arrange
        self.record(20, WaveStarted(wave="w2", project="shop", tasks=("B2",)))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[1].client_login_lost, False)

    def test_should_read_the_client_login_back_once_the_wave_is_resumed_from_its_pause_on_it(self):
        for case, reason, expected in [
            ("resumed from its pause on the client login", "client_login", False),
            ("resumed from another pause", "quota", True),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(20, WaveResumed(wave="w1", reason=reason))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].client_login_lost, expected)

    def test_should_mark_the_client_login_lost_again_by_a_run_that_failed_to_authenticate_after_the_resume(self):
        # Arrange
        self.record(20, WaveResumed(wave="w1", reason="client_login"))
        self.record(10, create_run_finished("r2", wave="w1", task="B1", outcome="failed", error_class=LOGIN_EXPIRED))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].client_login_lost, True)

    def test_should_note_the_task_stopped_by_the_login_while_its_last_finished_run_failed_to_authenticate(self):
        for case, later_error_class, expected in [
            ("a later run that failed to authenticate", LOGIN_EXPIRED, True),
            ("a later run ended on another failure", "execution", False),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(
                    10, create_run_finished("r2", wave="w1", task="B1", outcome="failed", error_class=later_error_class)
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].stopped_by_login, expected)

    def test_should_keep_the_task_stopped_by_the_login_once_its_wave_is_resumed_so_the_tick_launches_it_again(self):
        # Arrange
        self.record(20, WaveResumed(wave="w1", reason="client_login"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].stopped_by_login, True)


class BuildSnapshotOfTasksInVerifyingTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.shop_forge = "github"
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1", "B2", "B3", "B4")))
        self.record(60, WaveStarted(wave="w4", project="shop", tasks=("B1",)))
        self.record(50, TaskState(wave="w1", task="B1", state="verifying"))
        self.record(50, TaskState(wave="w1", task="B2", state="verifying"))
        self.record(50, TaskState(wave="w1", task="B4", state="verifying"))
        self.record(45, create_verdict("B1", "0e1d2c3", "pass"))
        self.record(45, create_preflight("B2"))
        self.record(42, create_review_run_finished("r0", "B2"))
        self.record(40, create_preflight("B1"))
        self.record(40, create_preflight("B2"))
        self.record(40, create_preflight("B4"))
        self.record(31, create_verdict("B1", "4f2a9c1", "changes"))
        self.record(30, create_review_run_finished("r1", "B1"))
        self.record(30, create_review_run_finished("r2", "B2", error_class="rate_limit"))
        self.record(30, create_run_finished("r4", wave="w1", task="B4"))
        self.record(
            29,
            dataclasses.replace(create_run_finished("r5", procedure="review-pr", wave="w4", task="B4"), slot="review"),
        )

    def test_should_carry_the_last_verdict_of_each_task_and_the_head_its_verification_ended_on(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks,
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    preflighted_head="4f2a9c1",
                    verdict=RecordedVerdict(head="4f2a9c1", verdict="changes"),
                    reviewed_head="4f2a9c1",
                    review_runs=("r1",),
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                ),
            ),
        )

    def test_should_mark_reported_the_task_whose_report_the_project_recorded(self):
        # Arrange
        self.record(20, TaskReported(project="shop", task="B2", run="r6", login=None))
        self.record(20, TaskReported(project="reef", task="B4", run="r7", login=None))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks,
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    preflighted_head="4f2a9c1",
                    verdict=RecordedVerdict(head="4f2a9c1", verdict="changes"),
                    reviewed_head="4f2a9c1",
                    review_runs=("r1",),
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                    reported=True,
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                ),
            ),
        )

    def test_should_list_the_review_runs_of_the_task_that_ended_on_the_model_since_its_last_preflight(self):
        for case, error_class, expected_runs in [
            ("a review run ended on a failure of its own", "execution", ("r8", "r9")),
            ("a review run cut by a rate limit", "rate_limit", ("r9",)),
            ("a review run that failed to authenticate", "authentication", ("r9",)),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(20, create_review_run_finished("r8", "B4", error_class=error_class))
                self.record(10, create_review_run_finished("r9", "B4"))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[3].review_runs, expected_runs)

    def test_should_set_aside_the_review_runs_ended_before_the_last_preflight_of_the_task(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[1].review_runs, ())

    def test_should_set_aside_the_review_runs_ended_before_the_last_requeue_of_the_task(self):
        # Arrange
        self.record(20, TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].review_runs, ())

    def test_should_take_no_head_as_reviewed_by_a_review_run_that_failed_to_authenticate(self):
        for case, error_class, expected_head in [
            ("a review run that failed to authenticate", "authentication", None),
            ("a review run ended on another failure", "execution", "4f2a9c1"),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(20, create_review_run_finished("r8", "B4", error_class=error_class))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[3].reviewed_head, expected_head)

    def test_should_set_aside_the_preflight_and_the_verdict_recorded_before_the_last_requeue_of_the_task(self):
        # Arrange
        self.record(25, dataclasses.replace(create_preflight("B1"), checks=(FAILING_BODY,)))
        self.record(20, TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[0],
            TaskFacts(
                name="B1",
                branch="feature/B1-task",
                last_action=datetime(2026, 10, 19, 8, 40, tzinfo=UTC),
                after=("B0",),
                pull_request=PULL_REQUEST,
                worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
            ),
        )

    def test_should_set_aside_the_head_reviewed_before_the_last_requeue_of_the_task(self):
        # Arrange
        self.record(20, TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].tasks[0].reviewed_head)

    def test_should_keep_the_preflight_and_the_verdict_of_the_other_tasks_of_the_wave_across_a_requeue(self):
        # Arrange
        self.record(35, create_verdict("B2", "4f2a9c1", "changes"))
        self.record(20, TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[1:],
            (
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                    verdict=RecordedVerdict(head="4f2a9c1", verdict="changes"),
                ),
                TaskFacts(
                    name="B3",
                    branch="feature/B3-task",
                    last_action=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
                    milestone="M4",
                ),
                TaskFacts(
                    name="B4",
                    branch="feature/B4-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                    preflighted_head="4f2a9c1",
                ),
            ),
        )


REQUEUE_REASON = "brigade wave requeue"
REBUILD_REASON = "the entity of the task amended on integration/w1"
FAILING_CHECKS = {"name": "checks", "result": "fail", "findings": ["tests: failure"]}
FAILING_BODY = {"name": "body", "result": "fail", "findings": ["the body names no task"]}
PASSING_PRIVACY = {"name": "privacy", "result": "ok", "findings": []}
MEASURED_SIZE = {"name": "size", "result": "info", "findings": ["3 files"]}


class BuildSnapshotOfTasksInRepairTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.shop_forge = "github"
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1", "B2", "B3", "B4")))
        self.record(60, WaveStarted(wave="w4", project="shop", tasks=("B1",)))
        self.record(50, dataclasses.replace(create_preflight("B1"), checks=(FAILING_BODY,)))
        self.record(49, TaskState(wave="w1", task="B1", state="fixing"))
        self.record(
            40, dataclasses.replace(create_preflight("B1"), checks=(FAILING_CHECKS, PASSING_PRIVACY, MEASURED_SIZE))
        )
        self.record(39, TaskState(wave="w1", task="B1", state="fixing"))
        self.record(38, TaskState(wave="w4", task="B1", state="fixing"))
        self.record(30, TaskState(wave="w1", task="B2", state="changes_requested"))

    def test_should_carry_the_failures_of_the_last_preflight_and_the_repair_rounds_taken(self):
        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].tasks[:2],
            (
                TaskFacts(
                    name="B1",
                    branch="feature/B1-task",
                    last_action=datetime(2026, 10, 19, 8, 21, tzinfo=UTC),
                    after=("B0",),
                    pull_request=PULL_REQUEST,
                    worktree=str(self.repository / ".brigade" / "worktrees" / "B1"),
                    preflighted_head="4f2a9c1",
                    preflight_failures=(PreflightFailure(name="checks", findings=("tests: failure",)),),
                    repair_rounds=2,
                ),
                TaskFacts(
                    name="B2",
                    branch="feature/B2-task",
                    last_action=datetime(2026, 10, 19, 8, 30, tzinfo=UTC),
                    pull_request=PULL_REQUEST,
                ),
            ),
        )

    def test_should_count_a_round_for_each_repair_run_and_none_for_a_rebase_run(self):
        for case, second_launch, expected_rounds in [
            ("a check repair after a remediation", ("build", "w1", "B1"), 2),
            ("a rebase run after a remediation", ("rebase", "w1", "B1"), 1),
            ("a rebase run of another task at the same tick", ("rebase", "w1", "B2"), 2),
            ("a rebase run of the task in another wave at the same tick", ("rebase", "w4", "B1"), 2),
        ]:
            with self.subTest(case=case):
                # Arrange
                slot, wave, task = second_launch
                self.setUp()
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T081100Z-a00001", "w1", "B1"), "slot": "remediate"},
                    None,
                )
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T082100Z-a00002", wave, task), "slot": slot},
                    None,
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, expected_rounds)

    def test_should_count_no_round_recorded_before_the_last_verdict_or_the_last_requeue_of_the_task(self):
        for case, recorded_after_the_rounds, expected_rounds in [
            ("a verdict on the task", create_verdict("B1", "4f2a9c1", "changes"), 0),
            ("a requeue of the task", TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON), 0),
            ("a state the tick records", TaskState(wave="w1", task="B1", state="pr_open"), 2),
            ("a verdict on another task", create_verdict("B2", "4f2a9c1", "changes"), 2),
            (
                "a requeue of the task in another wave",
                TaskState(wave="w4", task="B1", state="pr_open", reason=REQUEUE_REASON),
                2,
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(35, recorded_after_the_rounds)

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, expected_rounds)

    def test_should_count_the_rounds_recorded_after_the_last_requeue_of_the_task(self):
        # Arrange
        self.record(35, TaskState(wave="w1", task="B1", state="pr_open", reason=REQUEUE_REASON))
        self.record(20, TaskState(wave="w1", task="B1", state="fixing"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, 1)

    def test_should_count_no_round_for_the_rebuild_of_the_task_to_its_amended_entity(self):
        # Arrange
        self.record(35, create_verdict("B1", "4f2a9c1", "changes"))
        self.record(30, TaskState(wave="w1", task="B1", state="fixing", reason=REBUILD_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, 0)

    def test_should_tell_the_rebuild_of_the_task_apart_by_the_reason_of_its_fixing_state(self):
        for case, reason, expected_rounds in [
            ("the reason of a rebuild", "the entity of the task amended on integration/w1", 0),
            ("the reason of another fixing state", "resumed after the quota reset", 1),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record(35, create_verdict("B1", "4f2a9c1", "changes"))
                self.record(30, TaskState(wave="w1", task="B1", state="fixing", reason=reason))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, expected_rounds)

    def test_should_count_no_round_for_two_rebuilds_of_the_task_in_a_row(self):
        # Arrange
        self.record(35, create_verdict("B1", "4f2a9c1", "changes"))
        self.record(30, TaskState(wave="w1", task="B1", state="fixing", reason=REBUILD_REASON))
        self.record(25, TaskState(wave="w1", task="B1", state="fixing", reason=REBUILD_REASON))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, 0)

    def test_should_count_one_round_for_a_repair_launched_after_two_rebuilds_of_the_task(self):
        # Arrange
        self.record(35, create_verdict("B1", "4f2a9c1", "changes"))
        self.record(30, TaskState(wave="w1", task="B1", state="fixing", reason=REBUILD_REASON))
        self.record(25, TaskState(wave="w1", task="B1", state="fixing", reason=REBUILD_REASON))
        self.record(20, TaskState(wave="w1", task="B1", state="fixing"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, 1)

    def test_should_count_no_round_for_a_repair_run_its_client_stopped_before_the_model(self):
        for case, error_class, expected_rounds in [
            ("a repair run cut by a rate limit", "rate_limit", 1),
            ("a repair run stopped by a lost client login", "authentication", 1),
            ("a repair run ended on another failure", "execution", 2),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T082100Z-a00002", "w1", "B1"), "slot": "remediate"},
                    None,
                )
                self.record(
                    30,
                    create_run_finished(
                        "20261019T082100Z-a00002", wave="w1", task="B1", outcome="failed", error_class=error_class
                    ),
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, expected_rounds)

    def test_should_count_no_round_for_the_resume_of_a_repair_run_cut_by_a_rate_limit(self):
        # Arrange
        write_run(
            self.paths.state_root,
            {**create_run_record("20261019T082100Z-a00002", "w1", "B1"), "slot": "remediate"},
            None,
        )
        self.record(
            30,
            create_run_finished(
                "20261019T082100Z-a00002", wave="w1", task="B1", outcome="failed", error_class="rate_limit"
            ),
        )
        self.record(29, TaskState(wave="w1", task="B1", state="blocked:quota"))
        self.record(20, TaskState(wave="w1", task="B1", state="fixing"))
        self.record(10, create_run_finished("20261019T082100Z-a00002", wave="w1", task="B1", outcome="done"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].repair_rounds, 1)

    def test_should_note_the_rate_limit_of_a_task_in_fixing_whose_repair_run_was_cut(self):
        # Arrange
        self.record(
            5,
            create_run_finished(
                "20261019T085500Z-a00003", wave="w1", task="B1", outcome="failed", error_class="rate_limit"
            ),
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].rate_limit, RateLimit(reset=None, client="claude-code"))

    def test_should_resume_a_task_paused_on_the_quota_in_the_state_it_held_before_its_pause(self):
        # Arrange
        self.record(
            5,
            create_run_finished(
                "20261019T085500Z-a00003", wave="w1", task="B1", outcome="failed", error_class="rate_limit"
            ),
        )
        self.record(4, TaskState(wave="w1", task="B1", state="blocked:quota"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.waves[0].tasks[0].resumed_state, "fixing")

    def test_should_carry_the_question_of_the_last_run_of_the_task_when_it_ended_blocked(self):
        for case, outcome, message, expected in [
            (
                "a question on one line",
                "blocked",
                "Keep the guard or drop it?\nbrigade-end: blocked",
                BlockedRun(run="20261019T083000Z-b10c4d", question="Keep the guard or drop it?"),
            ),
            (
                "a question over several lines",
                "blocked",
                "The rebase conflicts in plan.py.\n\nKeep the guard or drop it?\nbrigade-end: blocked",
                BlockedRun(
                    run="20261019T083000Z-b10c4d",
                    question="The rebase conflicts in plan.py. Keep the guard or drop it?",
                ),
            ),
            ("no final message", "blocked", None, BlockedRun(run="20261019T083000Z-b10c4d", question="")),
            ("a run delivered", "done", "Pushed.\nbrigade-end: done", None),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                write_run(self.paths.state_root, create_run_record("20261019T081100Z-a00001", "w1", "B1"), None)
                write_run(self.paths.state_root, create_run_record("20261019T083000Z-b10c4d", "w1", "B1"), None)
                self.record(
                    5,
                    dataclasses.replace(
                        create_run_finished("20261019T083000Z-b10c4d", wave="w1", task="B1", outcome=outcome),
                        message=message,
                    ),
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].blocked_run, expected)

    def test_should_carry_the_last_run_of_the_task_and_its_segment_when_it_ended_handed_over(self):
        for case, outcome, expected in [
            (
                "a run handed over at its third segment",
                "handed_over",
                HandedOverRun(run="20261019T083000Z-b10c4d", segments=3, slot="build"),
            ),
            ("a run delivered", "done", None),
            ("a run blocked", "blocked", None),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                write_run(self.paths.state_root, create_run_record("20261019T081100Z-a00001", "w1", "B1"), None)
                write_run(self.paths.state_root, create_run_record("20261019T083000Z-b10c4d", "w1", "B1"), None)
                self.record(
                    5,
                    create_run_finished(
                        "20261019T083000Z-b10c4d", segment=2, wave="w1", task="B1", outcome="handed_over"
                    ),
                )
                self.record(
                    4, create_run_finished("20261019T083000Z-b10c4d", segment=3, wave="w1", task="B1", outcome=outcome)
                )

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].handed_over_run, expected)

    def test_should_note_a_task_rebased_by_its_last_run_when_a_rebase_run_ended_done(self):
        for case, slot, outcome, expected in [
            ("a rebase run delivered", "rebase", "done", True),
            ("a rebase run blocked", "rebase", "blocked", False),
            ("a build run delivered", "build", "done", False),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T083000Z-4eba5e", "w1", "B1"), "slot": slot},
                    None,
                )
                self.record(5, create_run_finished("20261019T083000Z-4eba5e", wave="w1", task="B1", outcome=outcome))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].rebased_by_last_run, expected)

    def test_should_note_a_task_whose_last_run_is_a_rebase_run_whatever_its_outcome(self):
        for case, slot, outcome, expected in [
            ("a rebase run delivered", "rebase", "done", True),
            ("a rebase run blocked", "rebase", "blocked", True),
            ("a build run delivered", "build", "done", False),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T083000Z-4eba5e", "w1", "B1"), "slot": slot},
                    None,
                )
                self.record(5, create_run_finished("20261019T083000Z-4eba5e", wave="w1", task="B1", outcome=outcome))

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].last_run_is_a_rebase, expected)

    def test_should_note_a_task_whose_last_run_is_a_rebase_run_not_finished_yet(self):
        # Arrange
        write_run(
            self.paths.state_root, {**create_run_record("20261019T083000Z-4eba5e", "w1", "B1"), "slot": "rebase"}, None
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertTrue(snapshot.waves[0].tasks[0].last_run_is_a_rebase)

    def test_should_carry_no_blocked_run_while_the_last_run_of_the_task_has_not_finished(self):
        # Arrange
        write_run(self.paths.state_root, create_run_record("20261019T081100Z-a00001", "w1", "B1"), None)
        write_run(self.paths.state_root, create_run_record("20261019T083000Z-b10c4d", "w1", "B1"), None)
        self.record(
            20,
            dataclasses.replace(
                create_run_finished("20261019T081100Z-a00001", wave="w1", task="B1", outcome="blocked"),
                message="Keep the guard or drop it?\nbrigade-end: blocked",
            ),
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].tasks[0].blocked_run)


BLOCKED_REBASE_MESSAGE = "Keep the guard of plan.py or drop it?\nbrigade-end: blocked"
WAVE_BRANCH_RUN = None
PAUSE_ON_THE_BLOCKED_REBASE_RUN = WaveParked(
    wave="w1", reason="run 20261019T083000Z-4eba5e blocked: Keep the guard of plan.py or drop it?"
)


class BuildSnapshotOfARebaseRunOfAWaveBranchTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))

    def record_rebase_run(self, task: str | None, outcome: str) -> None:
        write_run(
            self.paths.state_root,
            {**create_run_record("20261019T083000Z-4eba5e", "w1", task), "slot": "rebase"},
            None,
        )
        self.record(
            5,
            dataclasses.replace(
                create_run_finished("20261019T083000Z-4eba5e", wave="w1", task=task, outcome=outcome),
                message=BLOCKED_REBASE_MESSAGE,
            ),
        )

    def test_should_carry_the_question_of_the_last_rebase_run_of_the_wave_branch_when_it_ended_blocked(self):
        for case, task, outcome, expected in [
            (
                "a rebase run of the wave branch blocked",
                WAVE_BRANCH_RUN,
                "blocked",
                BlockedRun(run="20261019T083000Z-4eba5e", question="Keep the guard of plan.py or drop it?"),
            ),
            ("a rebase run of the wave branch delivered", WAVE_BRANCH_RUN, "done", None),
            ("a rebase run of a task of the wave blocked", "B1", "blocked", None),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.record_rebase_run(task, outcome)

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].blocked_rebase, expected)

    def test_should_carry_no_blocked_rebase_run_once_the_wave_is_paused_on_it(self):
        # Arrange
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(4, PAUSE_ON_THE_BLOCKED_REBASE_RUN)

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].blocked_rebase)

    def test_should_carry_no_blocked_rebase_run_once_the_wave_parked_on_it_is_resumed(self):
        # Arrange
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(4, PAUSE_ON_THE_BLOCKED_REBASE_RUN)
        self.record(3, WaveResumed(wave="w1", reason="user"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].blocked_rebase)

    def test_should_carry_the_blocked_rebase_run_past_a_quota_pause_of_the_wave_and_its_resume(self):
        # Arrange
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(4, WaveBlocked(wave="w1", reason="quota", resume_at="2026-10-19T10:00:00Z"))
        self.record(3, WaveResumed(wave="w1", reason="quota"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].blocked_rebase,
            BlockedRun(run="20261019T083000Z-4eba5e", question="Keep the guard of plan.py or drop it?"),
        )

    def test_should_carry_no_blocked_rebase_run_ended_while_the_wave_was_paused_once_the_user_resumes_it(self):
        # Arrange
        self.record(6, WaveParked(wave="w1", reason="forge_account"))
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(3, WaveResumed(wave="w1", reason="forge_account"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].blocked_rebase)

    def test_should_carry_the_blocked_rebase_run_past_the_resume_of_another_wave(self):
        # Arrange
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(3, WaveResumed(wave="w2", reason="forge_account"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].blocked_rebase,
            BlockedRun(run="20261019T083000Z-4eba5e", question="Keep the guard of plan.py or drop it?"),
        )

    def test_should_carry_the_blocked_rebase_run_ended_after_the_user_resumed_the_wave(self):
        # Arrange
        self.record(7, WaveParked(wave="w1", reason="forge_account"))
        self.record(6, WaveResumed(wave="w1", reason="forge_account"))
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].blocked_rebase,
            BlockedRun(run="20261019T083000Z-4eba5e", question="Keep the guard of plan.py or drop it?"),
        )

    def test_should_carry_no_blocked_rebase_run_while_the_rebase_run_of_the_wave_branch_has_not_finished(self):
        # Arrange
        write_run(
            self.paths.state_root,
            {**create_run_record("20261019T083000Z-4eba5e", "w1", WAVE_BRANCH_RUN), "slot": "rebase"},
            None,
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].blocked_rebase)

    def test_should_carry_no_blocked_rebase_run_from_a_blocked_run_of_another_slot_on_the_wave_branch(self):
        # Arrange
        write_run(self.paths.state_root, create_run_record("20261019T083000Z-4eba5e", "w1", WAVE_BRANCH_RUN), None)
        self.record(
            5,
            dataclasses.replace(
                create_run_finished("20261019T083000Z-4eba5e", wave="w1", task=WAVE_BRANCH_RUN, outcome="blocked"),
                message=BLOCKED_REBASE_MESSAGE,
            ),
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.waves[0].blocked_rebase)

    def test_should_carry_the_blocked_rebase_run_when_another_wave_is_paused_after_it(self):
        # Arrange
        self.record_rebase_run(WAVE_BRANCH_RUN, "blocked")
        self.record(4, WaveParked(wave="w0", reason="user"))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.waves[0].blocked_rebase,
            BlockedRun(run="20261019T083000Z-4eba5e", question="Keep the guard of plan.py or drop it?"),
        )


class BuildSnapshotOfAWaveOfQueuedTasksTest(BuildSnapshotTestCase):
    def test_should_read_no_pull_request_of_a_queued_task(self):
        # Arrange
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1", "B2", "B3", "B4")))

        # Act
        self.build()

        # Assert
        self.assertEqual(self.reader.branches, [])


class BuildSnapshotOfARunningTaskOfAProjectWithoutAForgeTest(BuildSnapshotTestCase):
    def test_should_ask_no_forge_for_the_pull_request_of_the_task(self):
        # Arrange
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))
        self.record(50, TaskState(wave="w1", task="B1", state="running"))

        # Act
        self.build()

        # Assert
        self.assertEqual(self.reader.branches, [])


class BuildSnapshotOfAWaveBranchCutOnMainTest(BuildSnapshotTestCase):
    def test_should_read_each_task_of_a_tree_once_though_the_project_and_the_wave_both_read_it(self):
        # Arrange
        self.write_operational_corpus()
        self.record(60, WaveStarted(wave="w6", project="shop", branch="integration/w6", tasks=("B1",)))
        implemented_on_main = {"entities": [{"type": "TASK", "name": "B0"}]}
        self.remote_answers = {
            **answer_tree("integration/w6", MAIN_SHA),
            ("awawa", "status", "TASK", "--where", "STATUS==implemented", "--json", str(self.main_tree)): (
                ProcessAnswer(stdout=json.dumps(implemented_on_main))
            ),
            **AWAWA_ANSWERS.answer_no_incoming_refs(self.main_tree, "B1"),
        }

        # Act
        self.build()

        # Assert
        self.assertEqual(
            select_requests_opening_on(
                self.runner.requests,
                ("awawa", "show", "@TASK.B0"),
                ("awawa", "show", "@TASK.B1"),
                ("awawa", "show", "@TASK.B5"),
                ("awawa", "show", "@TASK.B6"),
            ),
            [
                ProcessRequest(
                    argv=("awawa", "show", "@TASK.B0", "--json", str(self.main_tree)),
                    cwd=str(self.main_tree),
                    timeout_s=300.0,
                    acceptable_exit_codes=(0, 1),
                ),
                ProcessRequest(
                    argv=("awawa", "show", "@TASK.B1", "--json", str(self.main_tree)),
                    cwd=str(self.main_tree),
                    timeout_s=300.0,
                    acceptable_exit_codes=(0, 1),
                ),
                ProcessRequest(
                    argv=("awawa", "show", "@TASK.B5", "--json", str(self.main_tree)),
                    cwd=str(self.main_tree),
                    timeout_s=300.0,
                    acceptable_exit_codes=(0, 1),
                ),
                ProcessRequest(
                    argv=("awawa", "show", "@TASK.B6", "--json", str(self.main_tree)),
                    cwd=str(self.main_tree),
                    timeout_s=300.0,
                    acceptable_exit_codes=(0, 1),
                ),
            ],
        )


class BuildSnapshotOfTheDescribedHeadOfAMilestoneTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.record(90, MilestoneBranchCut(project="shop", milestone="M4", branch="integration/delivery", login=None))
        self.record(80, MilestonePrOpened(project="shop", milestone="M4", pr=90, login=None))

    def test_should_carry_the_head_the_last_describe_of_the_milestone_named(self):
        # Arrange
        self.record(70, MilestonePrDescribed(project="shop", milestone="M4", pr=90, head="0123abc", login=None))
        self.record(60, MilestonePrDescribed(project="shop", milestone="M4", pr=90, head="4567def", login=None))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.milestones[0].described_head, "4567def")

    def test_should_carry_no_head_described_for_another_milestone(self):
        # Arrange
        self.record(70, MilestonePrDescribed(project="shop", milestone="M9", pr=91, head="89abcde", login=None))

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertIsNone(snapshot.milestones[0].described_head)


DELIVERED_HEAD = "5e6f7a8"
HEAD_OF_THE_BRANCH_OF_B1 = ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "feature/B1-task^{commit}")


class BuildSnapshotOfATaskDeliveredWithoutAForgeTest(BuildSnapshotTestCase):
    def test_should_note_the_head_of_the_task_branch_once_its_last_build_run_ended_done(self):
        for case, forge, slot, outcome, expected in [
            ("a build run delivered", "none", "build", "done", DELIVERED_HEAD),
            ("a build run blocked", "none", "build", "blocked", None),
            ("a rebase run delivered", "none", "rebase", "done", None),
            ("a build run delivered on GitHub", "github", "build", "done", None),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.shop_forge = forge
                self.write_operational_corpus()
                self.record(60, WaveStarted(wave="w1", project="shop", tasks=("B1",)))
                self.record(50, TaskState(wave="w1", task="B1", state="running"))
                write_run(
                    self.paths.state_root,
                    {**create_run_record("20261019T083000Z-b0d1e2", "w1", "B1"), "slot": slot},
                    None,
                )
                self.record(5, create_run_finished("20261019T083000Z-b0d1e2", wave="w1", task="B1", outcome=outcome))
                self.remote_answers = {HEAD_OF_THE_BRANCH_OF_B1: ProcessAnswer(stdout=f"{DELIVERED_HEAD}\n")}

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[0].delivered_head, expected)


ORDER_RUN_OF_TRIAGE = "20261019T082500Z-0a1b2c"
JUDGING_RUN_OF_TRIAGE = "20261019T082600Z-3d4e5f"
NEXT_JUDGING_RUN_OF_TRIAGE = "20261019T085500Z-6a7b8c"
RESET_AT_TEN = ResetHour(hour="10:00", timezone="UTC")
JUDGING_RECORD_KEPT = True
JUDGING_RECORD_PRUNED = False


class BuildSnapshotOfAStudyParkedByItsJudgingRunTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()

    def park_triage(self, error_class: str, *, judging_record_kept: bool) -> None:
        self.record(35, OrderStarted(project=None, kind="study", order="triage", run=ORDER_RUN_OF_TRIAGE))
        self.record(
            30,
            dataclasses.replace(
                create_run_finished(
                    JUDGING_RUN_OF_TRIAGE, procedure="study", slot="triage", outcome="failed", error_class=error_class
                ),
                reset=RESET_AT_TEN,
            ),
        )
        self.record(
            30,
            OrderParked(
                project=None,
                kind="study",
                order="triage",
                run=ORDER_RUN_OF_TRIAGE,
                step="judge",
                reason=f"the judging run {JUDGING_RUN_OF_TRIAGE} gave no answer",
            ),
        )
        if judging_record_kept:
            write_run(
                self.paths.state_root,
                {
                    **create_run_record(JUDGING_RUN_OF_TRIAGE, None, None),
                    "procedure": "study",
                    "slot": "triage",
                    "arguments": {"study": "triage", "run": ORDER_RUN_OF_TRIAGE},
                },
                None,
            )

    def test_should_carry_the_reset_of_the_rate_limit_that_parked_a_study(self):
        for case, error_class, judging_record_kept, expected in [
            ("cut by a rate limit", "rate_limit", JUDGING_RECORD_KEPT, datetime(2026, 10, 19, 10, 0, tzinfo=UTC)),
            ("ended on another error", "execution", JUDGING_RECORD_KEPT, None),
            ("cut by a rate limit, its record pruned", "rate_limit", JUDGING_RECORD_PRUNED, None),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.park_triage(error_class, judging_record_kept=judging_record_kept)

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.studies[1].quota_resume_at, expected)

    def test_should_carry_no_reset_for_a_study_resumed_after_its_reset_then_parked_on_another_cause(self):
        for case, events in [
            (
                "its next judging run ended on another error",
                (
                    create_run_finished(
                        NEXT_JUDGING_RUN_OF_TRIAGE,
                        procedure="study",
                        slot="triage",
                        outcome="failed",
                        error_class="execution",
                    ),
                    OrderParked(
                        project=None,
                        kind="study",
                        order="triage",
                        run=ORDER_RUN_OF_TRIAGE,
                        step="judge",
                        reason=f"the judging run {NEXT_JUDGING_RUN_OF_TRIAGE} gave no answer",
                    ),
                ),
            ),
            (
                "its output step failed",
                (
                    OrderParked(
                        project=None,
                        kind="study",
                        order="triage",
                        run=ORDER_RUN_OF_TRIAGE,
                        step="output",
                        reason="the answer could not be written",
                    ),
                ),
            ),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.park_triage("rate_limit", judging_record_kept=JUDGING_RECORD_KEPT)
                for event in events:
                    self.record(5, event)

                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertIsNone(snapshot.studies[1].quota_resume_at)


class BuildSnapshotOfTheLastActionOnATaskTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        self.record(300, TaskState(wave="w0", task="B1", state="parked"))
        self.record(200, WaveStarted(wave="w1", project="shop", tasks=("B1", "B2", "B4")))
        self.record(180, TaskState(wave="w1", task="B1", state="running"))
        self.record(120, create_run_finished("r1", wave="w1", task="B1", outcome="failed"))
        self.record(10, TaskState(wave="w0", task="B1", state="queued"))
        self.record(150, TaskState(wave="w1", task="B2", state="running"))
        self.record(90, TickActionFailed(action="RunPreflight", project="shop", wave="w1", task="B2", error="no"))
        self.record(5, create_verdict("B2", PULL_REQUEST_HEAD, "pass"))

    def test_should_take_the_latest_task_state_run_finished_or_failed_action_of_the_task_in_its_wave(self):
        for case, index, expected in [
            ("a run finished after its state", 0, datetime(2026, 10, 19, 7, 0, tzinfo=UTC)),
            ("a failed action after its state, a verdict apart", 1, datetime(2026, 10, 19, 7, 30, tzinfo=UTC)),
            ("no action since the start of its wave", 2, datetime(2026, 10, 19, 5, 40, tzinfo=UTC)),
        ]:
            with self.subTest(case=case):
                # Act
                snapshot, _ = self.build()

                # Assert
                self.assertEqual(snapshot.waves[0].tasks[index].last_action, expected)


class BuildSnapshotOfTheDelayOfAStallTest(BuildSnapshotTestCase):
    def test_should_read_the_delay_of_a_stall_from_config_toml(self):
        # Arrange
        self.write_operational_corpus()
        configuration_file = self.root / "config.toml"
        configuration_file.write_text("stall_after = 90\n")
        self.configuration = parse_configuration(configuration_file)

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(snapshot.stall_after, 90)


def _refuse_to_read_the_recipe(runtime: Runtime, order: Order) -> None:
    raise BrigadeError(f"no recipe {order.recipe}")


class BuildSnapshotOfTheRecipesOfTheOrdersTest(BuildSnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.write_operational_corpus()
        hourly = [
            {"name": "RECIPE", "atoms": ['"usage-report"']},
            {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
            {"name": "EVERY", "atoms": ['"1h"']},
            {"name": "STATUS", "atoms": ['"active"']},
        ]
        self.remote_answers = AWAWA_ANSWERS.answer_entities(self.paths.config_root, "ORDER", {"hourly": hourly})

    def _park_for_its_recipe(self) -> None:
        self.record(
            25,
            OrderParked(
                project="shop", kind="usage-report", order="hourly", run=None, step=None, reason="schema: refused"
            ),
        )

    def test_should_carry_the_refusal_of_the_recipe_of_a_due_order(self):
        # Act
        snapshot, _ = self.build(find_recipe_refusal=lambda runtime, order: "schema: refused")

        # Assert
        self.assertEqual(snapshot.orders[0].recipe_refusal, "schema: refused")

    def test_should_read_no_recipe_of_an_order_that_is_not_due(self):
        # Arrange
        self.record(10, OrderStarted(project="shop", kind="usage-report", order="hourly", run=SECOND_RUN))

        # Act
        snapshot, _ = self.build(find_recipe_refusal=lambda runtime, order: "schema: refused")

        # Assert
        self.assertIsNone(snapshot.orders[0].recipe_refusal)

    def test_should_leave_to_its_launch_a_due_order_whose_recipe_cannot_be_read(self):
        # Act
        snapshot, _ = self.build(find_recipe_refusal=_refuse_to_read_the_recipe)

        # Assert
        self.assertIsNone(snapshot.orders[0].recipe_refusal)

    def test_should_keep_waiting_an_order_parked_for_a_recipe_that_cannot_be_read(self):
        # Arrange
        self._park_for_its_recipe()

        # Act
        snapshot, _ = self.build(find_recipe_refusal=_refuse_to_read_the_recipe)

        # Assert
        self.assertEqual(snapshot.orders[0].recipe_refusal, "no recipe usage-report")


class BuildSnapshotOfTheOrdersTest(BuildSnapshotTestCase):
    def test_should_carry_the_orders_by_their_last_run_and_their_live_runs(self):
        # Arrange
        self.write_operational_corpus()
        self.record(30, OrderStarted(project="shop", kind="usage-report", order="nightly", run=FIRST_RUN))
        self.record(
            25,
            OrderParked(
                project="shop", kind="usage-report", order="nightly", run=FIRST_RUN, step="1-gate", reason="red"
            ),
        )
        self.record(10, OrderStarted(project="shop", kind="usage-report", order="hourly", run=SECOND_RUN))
        live_run = self.paths.state_root / "runs" / SECOND_RUN
        live_run.mkdir(parents=True)
        (live_run / "order.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "order": {"name": "hourly", "project": "shop"},
                    "recipe": {"name": "usage-report", "max_wall": 30, "steps": []},
                }
            ),
            encoding="utf-8",
        )
        os.utime(live_run / "order.json", ((FIXED_NOW - timedelta(minutes=10)).timestamp(),) * 2)
        record_run_pid(live_run, os.getpid())
        order_fields = [
            {"name": "RECIPE", "atoms": ['"usage-report"']},
            {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
            {"name": "EVERY", "atoms": ['"1h"']},
            {"name": "STATUS", "atoms": ['"active"']},
        ]
        self.remote_answers = AWAWA_ANSWERS.answer_entities(
            self.paths.config_root, "ORDER", {"hourly": order_fields, "nightly": order_fields}
        )

        # Act
        snapshot, _ = self.build()

        # Assert
        self.assertEqual(
            snapshot.orders,
            (
                OrderFacts(
                    name="hourly",
                    every="1h",
                    status="active",
                    last_started=FIXED_NOW - timedelta(minutes=10),
                    parked=False,
                ),
                OrderFacts(
                    name="nightly",
                    every="1h",
                    status="active",
                    last_started=FIXED_NOW - timedelta(minutes=30),
                    parked=True,
                ),
            ),
        )
        self.assertEqual(
            snapshot.live_order_runs,
            (
                LiveOrderRun(
                    order="hourly",
                    recipe="usage-report",
                    run=SECOND_RUN,
                    started=FIXED_NOW - timedelta(minutes=10),
                    max_wall=30,
                ),
            ),
        )
