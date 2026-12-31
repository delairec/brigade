import json
import tempfile
import unittest
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import BrigadeError
from brigade.ledger.milestone_rebase_launched import MilestoneRebaseLaunched
from brigade.ledger.milestone_rebased import MilestoneRebased
from brigade.system.hold_lock_without_waiting import hold_lock_without_waiting
from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.run_process import ProcessRequest
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.head_proof import HeadProof, HoldingHead
from brigade.tick.read_commit_checks import read_commit_checks
from brigade.waves.rebase_milestone_branches import BranchRebaseRun, MilestoneBranchesRebase, rebase_milestone_branches
from tests.unit.commands.command_runtime import write_ledger
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.scripted_processes import ScriptedProcesses
from tests.unit.select_argvs_run_in import select_argvs_run_in
from tests.unit.select_commands_opening_on import select_commands_opening_on

REPOSITORY = "/srv/shop"
MILESTONE_BRANCH = "integration/dashboard"
FORGE_MILESTONE_BRANCH = "origin/integration/dashboard"
MILESTONE_WORKTREE = "/srv/shop/.brigade/worktrees/integration-dashboard"
WAVE_WORKTREE = "/srv/shop/.brigade/worktrees/integration-shop_w1"
MILESTONE_HEAD = "5e2a7c1"
WAVE_HEAD = "c3d9f04"
REBASED_MILESTONE_HEAD = "9b41d08"
REBASED_WAVE_HEAD = "e70f3a2"
MAIN_HEAD = "7d3f9a2"
LAUNCHED_RUN = "20261111T090000Z-1a2b3c"
STOPPED_ON_A_CONFLICT = 1
REBASE_IN_PROGRESS = 0
GIT_REBASE = ("git", "rebase")
GIT_PUSH = ("git", "push")
GIT_RESET = ("git", "reset")
NPM = ("npm",)
AWAWA = ("awawa",)
NPM_CI = ("npm", "ci")
NPM_TEST = ("npm", "test")
AWAWA_LINT = ("awawa", "lint", "--strict", ".")
CHECK_FAILED = 1
CUT_OF_M3 = {
    "schema_version": 1,
    "ts": "2026-10-28T09:00:00Z",
    "event": "milestone.branch_cut",
    "project": "shop",
    "milestone": "M3",
    "branch": MILESTONE_BRANCH,
    "login": "octo-bot",
}
OPEN_WAVE_OF_M3 = {
    "schema_version": 2,
    "ts": "2026-10-28T10:00:00Z",
    "event": "wave.started",
    "wave": "shop_w1",
    "project": "shop",
    "branch": "integration/shop_w1",
    "tasks": ["S20"],
}
OPEN_WAVE_OF_NO_MILESTONE = {
    "schema_version": 2,
    "ts": "2026-10-28T11:00:00Z",
    "event": "wave.started",
    "wave": "shop_w2",
    "project": "shop",
    "branch": "integration/shop_w2",
    "tasks": ["S7"],
}
NO_WORKTREE = ""
FORGE_ENVIRONMENT = {"GH_TOKEN": "token-of-the-cli-key"}


def _read_forge_environment(key: str) -> dict:
    return FORGE_ENVIRONMENT


def _read_login() -> str:
    return "octo-bot"


def _fail_to_read_login() -> str:
    raise BrigadeError("gh api user failed")


def _create_project(forge: str) -> Entity:
    return Entity(
        name="shop",
        fields=(
            EntityField(name="PATH", value=REPOSITORY),
            EntityField(name="MAIN", value="main"),
            EntityField(name="FORGE", value=forge),
        ),
    )


class CheckRunsListingDouble:
    def __init__(self):
        self.check_runs: list[dict] = []

    def list_check_runs(self, repository: str, branch: str) -> list[dict]:
        return self.check_runs


class RebaseMilestoneBranchesTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.processes = ScriptedProcesses()
        self.processes.answer_recipes(
            Path(MILESTONE_WORKTREE), {"setup": (("npm", "ci"),), "acceptance": (("npm", "test"),)}
        )
        self.forge = CheckRunsListingDouble()
        self.runtime = create_test_runtime(create_test_paths(self.root), run_process=self.processes)
        self.held: list[HoldingHead] = []
        self.record_commit_checks(MAIN_HEAD, exit_code=0)
        self.record_commit_checks(MILESTONE_HEAD, exit_code=0)
        for ref, head in (
            ("origin/main", MAIN_HEAD),
            ("main", MAIN_HEAD),
            (FORGE_MILESTONE_BRANCH, MILESTONE_HEAD),
            (MILESTONE_BRANCH, MILESTONE_HEAD),
        ):
            self.processes.answer(
                ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"), stdout=f"{head}\n"
            )
        self.launched: list[BranchRebaseRun] = []
        self.live_worktrees: set[Path] = set()
        self.rebase_exit_codes = {MILESTONE_WORKTREE: 0, WAVE_WORKTREE: 0}
        self.heads_after_rebase = {MILESTONE_WORKTREE: REBASED_MILESTONE_HEAD, WAVE_WORKTREE: REBASED_WAVE_HEAD}
        self.rebased_worktrees: set[str] = set()
        self.read_login = _read_login
        self.failing_check: tuple[str, ...] | None = None
        write_ledger(self.root, [CUT_OF_M3, OPEN_WAVE_OF_M3, OPEN_WAVE_OF_NO_MILESTONE])
        self.processes.answer(("git", "worktree", "list", "--porcelain", "-z"), stdout=NO_WORKTREE)
        self.processes.answer(("git", "worktree", "add", "--quiet", MILESTONE_WORKTREE, MILESTONE_BRANCH))
        self.processes.answer(("git", "worktree", "add", "--quiet", WAVE_WORKTREE, "integration/shop_w1"))
        self.processes.answer_by(("git", "rev-parse", "HEAD"), self.answer_head)
        self.processes.answer(("git", "rev-parse", "--quiet", "--verify", "REBASE_HEAD"), exit_code=REBASE_IN_PROGRESS)
        self.processes.answer(("git", "rebase", "--abort"))
        for check in (NPM_CI, NPM_TEST, ("awawa", "fmt", "--check", "."), AWAWA_LINT):
            self.processes.answer_by(check, self.answer_check)
        for branch, head in ((MILESTONE_BRANCH, MILESTONE_HEAD), ("integration/shop_w1", WAVE_HEAD)):
            self.processes.answer(
                ("git", "push", "--quiet", f"--force-with-lease={branch}:{head}", "origin", f"HEAD:{branch}")
            )

    def launch_rebase_run(self, run: BranchRebaseRun) -> str:
        self.launched.append(run)
        return LAUNCHED_RUN

    def record_commit_checks(self, commit: str, exit_code: int) -> None:
        record = self.root / "state" / "commit-checks" / "shop" / f"{commit}.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "project": "shop",
                    "commit": commit,
                    "checks": [{"command": "npm test", "exit_code": exit_code}],
                }
            ),
            encoding="utf-8",
        )

    def answer_head(self, request: ProcessRequest) -> tuple[int, str, str]:
        if request.cwd in self.rebased_worktrees:
            return 0, f"{self.heads_after_rebase[request.cwd]}\n", ""
        return 0, f"{MILESTONE_HEAD if request.cwd == MILESTONE_WORKTREE else WAVE_HEAD}\n", ""

    def answer_check(self, request: ProcessRequest) -> tuple[int, str, str]:
        if request.argv == self.failing_check:
            return CHECK_FAILED, "FAIL: test_should_read_the_references_of_each_task_once\n", ""
        return 0, "", ""

    def answer_rebase(self, request: ProcessRequest) -> tuple[int, str, str]:
        if self.rebase_exit_codes[request.cwd] == 0:
            self.rebased_worktrees.add(request.cwd)
        return self.rebase_exit_codes[request.cwd], "", ""

    def register_project(self, forge: str) -> Entity:
        self.processes.answer(("git", "fetch", "--quiet", "origin", "main"))
        self.processes.answer(("git", "fetch", "--quiet", "origin", MILESTONE_BRANCH))
        self.processes.answer(("git", "fetch", "--quiet", "origin", "integration/shop_w1"))
        self.processes.answer(("git", "reset", "--quiet", "--hard", "origin/integration/dashboard"))
        self.processes.answer(("git", "reset", "--quiet", "--hard", "origin/integration/shop_w1"))
        self.processes.answer(("git", "reset", "--quiet", "--hard", MILESTONE_BRANCH))
        self.processes.answer(("git", "reset", "--quiet", "--hard", "integration/shop_w1"))
        self.processes.answer_by(("git", "rebase", "--fork-point", "origin/main"), self.answer_rebase)
        self.processes.answer_by(("git", "rebase", "--fork-point", "main"), self.answer_rebase)
        for main in ("origin/main", "main"):
            self.processes.answer(
                ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{main}^{{commit}}"),
                stdout=f"{MAIN_HEAD}\n",
            )
        for milestone in (MILESTONE_BRANCH, FORGE_MILESTONE_BRANCH):
            self.processes.answer_by(("git", "rebase", "--fork-point", milestone), self.answer_rebase)
        return _create_project(forge)

    def rebase(self, forge: str = "github") -> MilestoneRebased | None:
        project = self.register_project(forge)
        rebase = MilestoneBranchesRebase(
            project=project,
            milestone="M3",
            branch=MILESTONE_BRANCH,
            worktree_root=None,
            read_environment=_read_forge_environment,
            is_run_live_on=lambda worktree: worktree in self.live_worktrees,
            launch_rebase_run=self.launch_rebase_run,
            read_login=self.read_login,
            name_holding_head=self.held.append,
            list_check_runs=self.forge.list_check_runs,
        )
        return rebase_milestone_branches(self.runtime, rebase)


class RebaseMilestoneBranchesBetweenGreenHeadsTest(RebaseMilestoneBranchesTestCase):
    def test_should_rebase_nothing_onto_a_red_main_branch_and_name_it(self):
        # Arrange
        self.record_commit_checks(MAIN_HEAD, exit_code=CHECK_FAILED)

        # Act
        rebased = self.rebase()

        # Assert
        self.assertIsNone(rebased)
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_REBASE), [])
        self.assertEqual(
            self.held,
            [HoldingHead(branch="main", proof=HeadProof(commit=MAIN_HEAD, state="red", failed_commands=("npm test",)))],
        )

    def test_should_rebase_no_red_milestone_branch_and_name_it(self):
        # Arrange
        self.record_commit_checks(MILESTONE_HEAD, exit_code=CHECK_FAILED)

        # Act
        rebased = self.rebase()

        # Assert
        self.assertIsNone(rebased)
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_REBASE), [])
        self.assertEqual(
            self.held,
            [
                HoldingHead(
                    branch=MILESTONE_BRANCH,
                    proof=HeadProof(commit=MILESTONE_HEAD, state="red", failed_commands=("npm test",)),
                )
            ],
        )

    def test_should_rebase_onto_a_main_branch_whose_check_runs_of_the_forge_passed_on_its_head(self):
        # Arrange
        self.record_commit_checks(MAIN_HEAD, exit_code=CHECK_FAILED)
        self.forge.check_runs = [
            {
                "pull_request": None,
                "branch": "main",
                "head": MAIN_HEAD,
                "name": "unit",
                "conclusion": "success",
                "link": "https://github.com/delairec/shop/actions/runs/1/job/2",
            }
        ]

        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_REBASE),
            [(MILESTONE_WORKTREE, ("git", "rebase", "--fork-point", "origin/main"))],
        )


class RebaseMilestoneBranchesOntoTheMainBranchTest(RebaseMilestoneBranchesTestCase):
    def test_should_rebase_the_milestone_branch_of_the_forge_onto_the_main_branch_of_the_forge(self):
        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_RESET)[0],
            (MILESTONE_WORKTREE, ("git", "reset", "--quiet", "--hard", "origin/integration/dashboard")),
        )
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_REBASE),
            [(MILESTONE_WORKTREE, ("git", "rebase", "--fork-point", "origin/main"))],
        )

    def test_should_rebase_in_the_worktree_the_milestone_branch_already_holds_without_adding_one(self):
        # Arrange
        self.processes.answer(
            ("git", "worktree", "list", "--porcelain", "-z"),
            stdout=f"worktree {MILESTONE_WORKTREE}\0HEAD {MILESTONE_HEAD}\0branch refs/heads/{MILESTONE_BRANCH}\0\0",
        )

        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, ("git", "worktree", "add")),
            [],
        )
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_REBASE),
            [(MILESTONE_WORKTREE, ("git", "rebase", "--fork-point", "origin/main"))],
        )

    def test_should_add_the_worktree_of_the_milestone_branch_where_its_place_holds_another_branch(self):
        # Arrange
        self.processes.answer(
            ("git", "worktree", "list", "--porcelain", "-z"),
            stdout=f"worktree {MILESTONE_WORKTREE}\0HEAD {MILESTONE_HEAD}\0branch refs/heads/task/shop_w1/S20\0\0",
        )

        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, ("git", "worktree", "add"))[0],
            (REPOSITORY, ("git", "worktree", "add", "--quiet", MILESTONE_WORKTREE, MILESTONE_BRANCH)),
        )

    def test_should_push_the_rebased_milestone_branch_with_a_lease_on_its_head_on_the_forge(self):
        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_PUSH),
            [
                (
                    MILESTONE_WORKTREE,
                    (
                        "git",
                        "push",
                        "--quiet",
                        "--force-with-lease=integration/dashboard:5e2a7c1",
                        "origin",
                        "HEAD:integration/dashboard",
                    ),
                )
            ],
        )

    def test_should_rebase_the_local_milestone_branch_onto_the_local_main_branch_without_a_forge(self):
        # Act
        self.rebase("none")

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, GIT_REBASE),
            [(MILESTONE_WORKTREE, ("git", "rebase", "--fork-point", "main"))],
        )

    def test_should_push_nothing_without_a_forge(self):
        # Act
        self.rebase("none")

        # Assert
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_PUSH), [])

    def test_should_rebase_under_the_worktrees_lock_of_the_project(self):
        # Arrange
        held = []

        def answer_rebase_with_the_lock_tried(request: ProcessRequest) -> tuple[int, str, str]:
            with hold_lock_without_waiting(self.root / "state" / "locks" / "worktrees-shop.lock") as acquired:
                held.append(not acquired)
            return 0, "", ""

        project = self.register_project("github")
        self.processes.answer_by(("git", "rebase", "--fork-point", "origin/main"), answer_rebase_with_the_lock_tried)
        rebase = MilestoneBranchesRebase(
            project=project,
            milestone="M3",
            branch=MILESTONE_BRANCH,
            worktree_root=None,
            read_environment=_read_forge_environment,
            is_run_live_on=lambda worktree: False,
            launch_rebase_run=self.launch_rebase_run,
            read_login=_read_login,
            name_holding_head=self.held.append,
            list_check_runs=self.forge.list_check_runs,
        )

        # Act
        rebase_milestone_branches(self.runtime, rebase)

        # Assert
        self.assertEqual(held, [True])


class RebaseMilestoneBranchesCheckedBeforeTheirPushTest(RebaseMilestoneBranchesTestCase):
    def test_should_set_up_and_run_the_acceptance_commands_on_the_rebased_milestone_branch_alone(self):
        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            select_commands_opening_on(self.processes.requests, NPM),
            [(MILESTONE_WORKTREE, ("npm", "ci")), (MILESTONE_WORKTREE, ("npm", "test"))],
        )

    def test_should_run_the_checks_of_the_corpus_on_the_rebased_milestone_branch(self):
        # Act
        self.rebase()

        # Assert
        commands = select_commands_opening_on(self.processes.requests, AWAWA)
        self.assertIn((MILESTONE_WORKTREE, ("awawa", "fmt", "--check", ".")), commands)
        self.assertIn((MILESTONE_WORKTREE, ("awawa", "lint", "--strict", ".")), commands)

    def test_should_keep_the_checks_of_the_rebased_head_in_the_record_by_commit(self):
        # Arrange
        self.failing_check = NPM_TEST

        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            read_commit_checks(self.runtime.paths.state_root, "shop", REBASED_MILESTONE_HEAD),
            CommitChecks(
                project="shop",
                commit=REBASED_MILESTONE_HEAD,
                results=(
                    CommandResult(command="npm ci", exit_code=0),
                    CommandResult(command="npm test", exit_code=1),
                    CommandResult(command="awawa fmt --check .", exit_code=0),
                    CommandResult(command="awawa lint --strict .", exit_code=0),
                ),
            ),
        )

    def test_should_check_no_milestone_branch_the_rebase_left_where_it_was(self):
        # Arrange
        self.heads_after_rebase[MILESTONE_WORKTREE] = MILESTONE_HEAD

        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_commands_opening_on(self.processes.requests, NPM), [])


class RebaseMilestoneBranchesFailingTheirChecksTest(RebaseMilestoneBranchesTestCase):
    def assert_a_rebase_run_of_the_milestone_branch_onto_the_main_branch(self) -> None:
        self.assertEqual(
            self.launched,
            [
                BranchRebaseRun(
                    project="shop", worktree=Path(MILESTONE_WORKTREE), branch=MILESTONE_BRANCH, base="main", wave=None
                )
            ],
        )

    def test_should_launch_a_rebase_run_of_the_milestone_branch_whose_rebased_head_fails_its_setup(self):
        # Arrange
        self.failing_check = NPM_CI

        # Act
        self.rebase()

        # Assert
        self.assert_a_rebase_run_of_the_milestone_branch_onto_the_main_branch()

    def test_should_launch_a_rebase_run_of_the_milestone_branch_whose_rebased_head_fails_an_acceptance_command(self):
        # Arrange
        self.failing_check = NPM_TEST

        # Act
        self.rebase()

        # Assert
        self.assert_a_rebase_run_of_the_milestone_branch_onto_the_main_branch()

    def test_should_launch_a_rebase_run_of_the_milestone_branch_whose_rebased_head_fails_a_check_of_the_corpus(self):
        # Arrange
        self.failing_check = AWAWA_LINT

        # Act
        self.rebase()

        # Assert
        self.assert_a_rebase_run_of_the_milestone_branch_onto_the_main_branch()

    def test_should_push_no_milestone_branch_whose_rebased_head_fails_a_check(self):
        # Arrange
        self.failing_check = NPM_TEST

        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_PUSH), [])

    def test_should_touch_no_wave_branch_when_the_rebased_milestone_branch_fails_a_check(self):
        # Arrange
        self.failing_check = NPM_TEST

        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_argvs_run_in(self.processes.requests, WAVE_WORKTREE), [])

    def test_should_answer_the_launch_of_the_rebase_run_with_the_head_the_milestone_branch_had_before_its_rebase(self):
        # Arrange
        self.failing_check = NPM_TEST

        # Act
        rebased = self.rebase()

        # Assert
        self.assertEqual(
            rebased,
            MilestoneRebaseLaunched(
                project="shop",
                milestone="M3",
                branch=MILESTONE_BRANCH,
                run="20261111T090000Z-1a2b3c",
                main_head="7d3f9a2",
                branch_head="5e2a7c1",
            ),
        )


class RebaseMilestoneBranchesBesideAnOpenWaveTest(RebaseMilestoneBranchesTestCase):
    def test_should_leave_the_branch_an_open_wave_of_the_milestone_recorded_at_its_start(self):
        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_argvs_run_in(self.processes.requests, WAVE_WORKTREE), [])


class RebaseMilestoneBranchesStoppedOnAConflictTest(RebaseMilestoneBranchesTestCase):
    def test_should_abort_the_rebase_of_the_milestone_branch_and_launch_a_rebase_run_onto_the_main_branch(self):
        # Arrange
        self.rebase_exit_codes[MILESTONE_WORKTREE] = STOPPED_ON_A_CONFLICT
        # Act
        self.rebase()

        # Assert
        self.assertEqual(
            self.launched,
            [
                BranchRebaseRun(
                    project="shop", worktree=Path(MILESTONE_WORKTREE), branch=MILESTONE_BRANCH, base="main", wave=None
                )
            ],
        )

    def test_should_push_no_branch_whose_rebase_stopped(self):
        # Arrange
        self.rebase_exit_codes[MILESTONE_WORKTREE] = STOPPED_ON_A_CONFLICT
        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_PUSH), [])

    def test_should_touch_no_branch_whose_worktree_a_live_run_holds(self):
        # Arrange
        self.live_worktrees = {Path(MILESTONE_WORKTREE)}
        # Act
        self.rebase()

        # Assert
        self.assertEqual(select_argvs_run_in(self.processes.requests, MILESTONE_WORKTREE), [])


class RebaseMilestoneBranchesRecordedTest(RebaseMilestoneBranchesTestCase):
    def test_should_answer_the_clean_rebase_of_the_milestone_branch_with_its_heads_and_no_wave(self):
        # Act
        rebased = self.rebase()

        # Assert
        self.assertEqual(
            rebased,
            MilestoneRebased(
                project="shop",
                milestone="M3",
                branch=MILESTONE_BRANCH,
                before="5e2a7c1",
                after="9b41d08",
                waves=(),
                login="octo-bot",
            ),
        )

    def test_should_answer_the_clean_rebase_with_no_login_without_a_forge(self):
        # Act
        rebased = self.rebase("none")

        # Assert
        self.assertEqual(
            rebased,
            MilestoneRebased(
                project="shop",
                milestone="M3",
                branch=MILESTONE_BRANCH,
                before="5e2a7c1",
                after="9b41d08",
                waves=(),
                login=None,
            ),
        )

    def test_should_answer_the_launch_of_the_rebase_run_with_the_heads_of_the_main_and_milestone_branches(self):
        for case, forge in [("on the forge", "github"), ("without a forge", "none")]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                self.rebase_exit_codes[MILESTONE_WORKTREE] = STOPPED_ON_A_CONFLICT

                # Act
                rebased = self.rebase(forge)

                # Assert
                self.assertEqual(
                    rebased,
                    MilestoneRebaseLaunched(
                        project="shop",
                        milestone="M3",
                        branch=MILESTONE_BRANCH,
                        run="20261111T090000Z-1a2b3c",
                        main_head="7d3f9a2",
                        branch_head="5e2a7c1",
                    ),
                )

    def test_should_answer_no_rebase_when_a_live_run_holds_the_worktree_of_the_milestone_branch(self):
        # Arrange
        self.live_worktrees = {Path(MILESTONE_WORKTREE)}

        # Act
        rebased = self.rebase()

        # Assert
        self.assertIsNone(rebased)

    def test_should_rebase_no_branch_when_the_login_of_the_cli_cannot_be_read(self):
        # Arrange
        self.read_login = _fail_to_read_login

        # Act
        with self.assertRaises(BrigadeError):
            self.rebase()

        # Assert
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_REBASE), [])

    def test_should_answer_no_rebase_when_the_rebase_left_the_head_of_the_milestone_branch_where_it_was(self):
        # Arrange
        self.heads_after_rebase[MILESTONE_WORKTREE] = MILESTONE_HEAD

        # Act
        rebased = self.rebase()

        # Assert
        self.assertIsNone(rebased)


class RebaseMilestoneBranchesWithARegisteredToolNotFoundTest(RebaseMilestoneBranchesTestCase):
    def setUp(self):
        super().setUp()
        link_registered_tools(self.runtime.paths, {"node": "/nonexistent/node"})
        self.failing_check = NPM_TEST
        self.held_rebase = HoldingHead(
            branch=MILESTONE_BRANCH,
            proof=HeadProof(
                commit="5e2a7c1-onto-7d3f9a2", state="red", failed_commands=("npm test",), missing_tools=("node",)
            ),
        )

    def test_should_hold_the_rebased_milestone_branch_whose_check_fails_and_launch_no_run(self):
        # Act
        outcome = self.rebase()

        # Assert
        self.assertIsNone(outcome)
        self.assertEqual(self.launched, [])
        self.assertEqual(self.held, [self.held_rebase])
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_PUSH), [])

    def test_should_rebase_nothing_again_until_the_tools_the_heads_or_the_checks_change(self):
        # Arrange
        self.rebase()
        self.rebased_worktrees.clear()
        self.processes.requests.clear()
        self.held.clear()

        # Act
        self.rebase()

        # Assert
        self.assertEqual(self.held, [self.held_rebase])
        self.assertEqual(select_commands_opening_on(self.processes.requests, GIT_REBASE), [])

    def test_should_rebase_again_once_the_tool_is_no_longer_registered(self):
        # Arrange
        self.rebase()
        self.rebased_worktrees.clear()
        no_tool = {}
        link_registered_tools(self.runtime.paths, no_tool)
        self.failing_check = None

        # Act
        outcome = self.rebase()

        # Assert
        self.assertEqual(outcome.after, REBASED_MILESTONE_HEAD)
