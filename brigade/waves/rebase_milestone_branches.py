import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from brigade.corpus.read_entities import Entity
from brigade.git.add_branch_worktree import BranchWorktree
from brigade.git.open_branch_worktree import open_branch_worktree
from brigade.git.push_with_lease import LeasedPush, push_with_lease
from brigade.git.read_head import read_head
from brigade.git.rebase_onto import rebase_onto
from brigade.git.resolve_commit import resolve_commit
from brigade.ledger.milestone_rebase_launched import MilestoneRebaseLaunched
from brigade.ledger.milestone_rebased import MilestoneRebased
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.hold_lock import hold_lock
from brigade.system.locate_worktrees_lock import locate_worktrees_lock
from brigade.system.parse_configuration import CLI_KEY
from brigade.tick.commit_checks import CommitChecks
from brigade.tick.head_proof import GREEN, RED, HeadEvidence, HeadProof, HoldingHead
from brigade.tick.judge_head import judge_head
from brigade.tick.prove_branch_head import NO_TASK_CHECK, BranchHead, prove_branch_head
from brigade.tick.read_current_commit_checks import read_current_commit_checks
from brigade.tick.run_commit_checks import run_commit_checks
from brigade.tick.write_commit_checks import write_commit_checks
from brigade.waves.locate_branch_worktree import locate_branch_worktree
from brigade.waves.locate_forge_branch import locate_forge_branch

PATH_FIELD = "PATH"
MAIN_FIELD = "MAIN"
NO_FORGE_CHECK = ()
NO_LOGIN = None
NO_WAVE_REBASED = ()


@dataclass(frozen=True)
class BranchRebaseRun:
    project: str
    worktree: Path
    branch: str
    base: str
    wave: str | None


@dataclass(frozen=True)
class MovedHead:
    before: str
    after: str


@dataclass(frozen=True)
class LaunchedRun:
    run: str
    main_head: str | None
    branch_head: str


@dataclass(frozen=True)
class MilestoneBranchesRebase:
    project: Entity
    milestone: str
    branch: str
    worktree_root: str | None
    read_environment: Callable[[str], dict]
    is_run_live_on: Callable[[Path], bool]
    launch_rebase_run: Callable[[BranchRebaseRun], str]
    read_login: Callable[[], str]
    name_holding_head: Callable[[HoldingHead], None]
    list_check_runs: Callable[[str, str], list[dict]]


def _locate_branch_worktree(rebase: MilestoneBranchesRebase, branch: str) -> Path:
    repository = Path(read_project_field(rebase.project, PATH_FIELD))
    return locate_branch_worktree(repository, rebase.worktree_root, branch)


def _take_branch(runtime: Runtime, rebase: MilestoneBranchesRebase, branch: str) -> BranchWorktree | None:
    path = _locate_branch_worktree(rebase, branch)
    if rebase.is_run_live_on(path):
        return None
    start = locate_forge_branch(runtime.run_process, rebase.project, branch, rebase.read_environment)
    worktree = BranchWorktree(path=path, branch=branch, start=start)
    open_branch_worktree(runtime.run_process, Path(read_project_field(rebase.project, PATH_FIELD)), worktree)
    return worktree


def _read_rebased_head(runtime: Runtime, worktree: Path, upstream: str) -> str | None:
    if not rebase_onto(runtime.run_process, worktree, upstream):
        return None
    return read_head(runtime.run_process, worktree)


def _push_branch(runtime: Runtime, rebase: MilestoneBranchesRebase, run: BranchRebaseRun, head: str) -> None:
    if is_on_a_forge(rebase.project):
        push = LeasedPush(
            worktree=run.worktree,
            branch=run.branch,
            expected_head=head,
            environment=rebase.read_environment(CLI_KEY),
        )
        push_with_lease(runtime.run_process, push)


def _judge_rebase(name: str, checks: CommitChecks | None) -> HeadProof:
    return judge_head(
        HeadEvidence(commit=name, forge_checks=NO_FORGE_CHECK, build_check=NO_TASK_CHECK, commit_checks=checks)
    )


def _check_rebased_head(runtime: Runtime, rebase: MilestoneBranchesRebase, worktree: Path, name: str) -> HeadProof:
    checks = run_commit_checks(runtime, rebase.project, worktree, read_head(runtime.run_process, worktree))
    proof = _judge_rebase(name, checks)
    if proof.missing_tools:
        write_commit_checks(runtime.paths.state_root, dataclasses.replace(checks, commit=name))
    return proof


def _find_holding_head(
    runtime: Runtime, rebase: MilestoneBranchesRebase, worktree: BranchWorktree, main: str
) -> HoldingHead | None:
    for branch, ref in ((read_project_field(rebase.project, MAIN_FIELD), main), (worktree.branch, worktree.start)):
        proof = prove_branch_head(
            runtime,
            BranchHead(
                project=rebase.project,
                repository=worktree.path,
                branch=branch,
                ref=ref,
                list_check_runs=rebase.list_check_runs,
            ),
        )
        if proof.state != GREEN:
            return HoldingHead(branch=branch, proof=proof)
    return None


def _rebase_milestone(
    runtime: Runtime, rebase: MilestoneBranchesRebase, branch: str, main: str
) -> MovedHead | LaunchedRun | None:
    worktree = _take_branch(runtime, rebase, branch)
    if worktree is None:
        return None
    held_by = _find_holding_head(runtime, rebase, worktree, main)
    if held_by is not None:
        rebase.name_holding_head(held_by)
        return None
    return _rebase_between_green_heads(runtime, rebase, worktree, main)


def _rebase_between_green_heads(
    runtime: Runtime, rebase: MilestoneBranchesRebase, worktree: BranchWorktree, main: str
) -> MovedHead | LaunchedRun | None:
    branch = worktree.branch
    base = read_project_field(rebase.project, MAIN_FIELD)
    run = BranchRebaseRun(project=rebase.project.name, worktree=worktree.path, branch=branch, base=base, wave=None)
    before = read_head(runtime.run_process, worktree.path)
    main_head = resolve_commit(runtime.run_process, worktree.path, main)
    name = f"{before}-onto-{main_head}"
    kept = _judge_rebase(name, read_current_commit_checks(runtime.paths, rebase.project.name, name))
    if kept.missing_tools:
        rebase.name_holding_head(HoldingHead(branch=branch, proof=kept))
        return None
    after = _read_rebased_head(runtime, worktree.path, main)
    proof = kept if after in (None, before) else _check_rebased_head(runtime, rebase, worktree.path, name)
    if proof.missing_tools:
        rebase.name_holding_head(HoldingHead(branch=branch, proof=proof))
        return None
    if after is None or proof.state == RED:
        return LaunchedRun(run=rebase.launch_rebase_run(run), main_head=main_head, branch_head=before)
    _push_branch(runtime, rebase, run, before)
    if after == before:
        return None
    return MovedHead(before=before, after=after)


def rebase_milestone_branches(
    runtime: Runtime, rebase: MilestoneBranchesRebase
) -> MilestoneRebased | MilestoneRebaseLaunched | None:
    project = rebase.project.name
    with hold_lock(locate_worktrees_lock(runtime.paths.lock_directory, project)):
        main_branch = read_project_field(rebase.project, MAIN_FIELD)
        main = locate_forge_branch(runtime.run_process, rebase.project, main_branch, rebase.read_environment)
        login = rebase.read_login() if is_on_a_forge(rebase.project) else NO_LOGIN
        outcome = _rebase_milestone(runtime, rebase, rebase.branch, main)
    if outcome is None:
        return None
    if isinstance(outcome, LaunchedRun):
        return MilestoneRebaseLaunched(
            project=project,
            milestone=rebase.milestone,
            branch=rebase.branch,
            run=outcome.run,
            main_head=outcome.main_head,
            branch_head=outcome.branch_head,
        )
    return MilestoneRebased(
        project=project,
        milestone=rebase.milestone,
        branch=rebase.branch,
        before=outcome.before,
        after=outcome.after,
        waves=NO_WAVE_REBASED,
        login=login,
    )
