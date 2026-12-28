import functools
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from brigade.corpus.read_entities import Entity
from brigade.git.list_branches_within import list_branches_within
from brigade.git.list_worktrees import Worktree
from brigade.git.read_last_move import read_last_move
from brigade.ledger.format_instant import format_instant
from brigade.registry.read_project_field import read_project_field
from brigade.system.run_process import ProcessRecord, ProcessRequest
from brigade.waves.locate_forge_branch import locate_forge_branch

STILLNESS_BEFORE_REMOVAL = timedelta(days=7)


@dataclass(frozen=True)
class UnproposedBranchFacts:
    project: str
    branch: str
    head: str
    last_move: datetime | None

    def to_document(self) -> dict:
        return {
            "project": self.project,
            "branch": self.branch,
            "head": self.head,
            "last_move": None if self.last_move is None else format_instant(self.last_move),
        }


@dataclass(frozen=True)
class UnproposedBranchesReading:
    project: Entity
    branches: tuple[str, ...]
    worktrees: tuple[Worktree, ...]
    excluded_branches: frozenset[tuple[str, str]]
    read_environment: Callable[[Entity, str], dict]
    now: datetime


def _list_removable_names(reading: UnproposedBranchesReading) -> frozenset[str]:
    main = read_project_field(reading.project, "MAIN")
    held = {worktree.branch for worktree in reading.worktrees}
    return frozenset(
        branch
        for branch in reading.branches
        if branch != main and branch not in held and (reading.project.name, branch) not in reading.excluded_branches
    )


def _is_moving(last_move: datetime | None, now: datetime) -> bool:
    return last_move is not None and now - last_move <= STILLNESS_BEFORE_REMOVAL


def read_unproposed_branches(
    run_process: Callable[[ProcessRequest], ProcessRecord], reading: UnproposedBranchesReading
) -> tuple[UnproposedBranchFacts, ...]:
    removable = _list_removable_names(reading)
    if not removable:
        return ()
    project = reading.project
    repository = Path(read_project_field(project, "PATH"))
    main = locate_forge_branch(
        run_process,
        project,
        read_project_field(project, "MAIN"),
        functools.partial(reading.read_environment, project),
    )
    within_main = (
        UnproposedBranchFacts(
            project=project.name,
            branch=branch.name,
            head=branch.head,
            last_move=read_last_move(run_process, repository, branch.name),
        )
        for branch in list_branches_within(run_process, repository, main)
        if branch.name in removable
    )
    return tuple(facts for facts in within_main if not _is_moving(facts.last_move, reading.now))
