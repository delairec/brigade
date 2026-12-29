import functools
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from brigade.collecting.read_local_branches import LocalBranches
from brigade.collecting.read_stale_worktrees import STALE_BRANCH, StaleWorktreesReading, read_stale_worktrees
from brigade.corpus.read_entities import Entity
from brigade.errors import BrigadeError
from brigade.git.find_remote_branch import RemoteBranch, find_remote_branch
from brigade.git.has_local_changes import has_local_changes
from brigade.git.holds_every_commit import CommitsSearch, holds_every_commit
from brigade.git.is_on_a_remote import is_on_a_remote
from brigade.git.list_worktrees import Worktree, list_worktrees
from brigade.git.read_branch_head import read_branch_head
from brigade.git.resolve_commit import resolve_commit
from brigade.registry.read_project_field import read_project_field
from brigade.runs.is_run_live_on import is_run_live_on
from brigade.system.parse_configuration import CLI_KEY
from brigade.system.run_process import ProcessRecord, ProcessRequest
from brigade.tick.read_unproposed_branches import (
    UnproposedBranchesReading,
    UnproposedBranchFacts,
    read_unproposed_branches,
)
from brigade.waves.locate_forge_branch import locate_forge_branch


@dataclass(frozen=True)
class LeftoverFacts:
    project: str
    branch: str | None
    worktree: str | None
    head: str
    reached_forge: bool
    run_live: bool
    locked: bool
    uncommitted: bool
    main_checkout: bool

    def to_document(self) -> dict:
        return {
            "project": self.project,
            "branch": self.branch,
            "worktree": self.worktree,
            "head": self.head,
            "reached_forge": self.reached_forge,
            "run_live": self.run_live,
            "locked": self.locked,
            "uncommitted": self.uncommitted,
            "main_checkout": self.main_checkout,
        }


@dataclass(frozen=True)
class LeftoverReading:
    projects: tuple[Entity, ...]
    excluded_branches: frozenset[tuple[str, str]]
    state_root: Path
    is_alive: Callable[[Path], bool]
    read_local_branches: Callable[[Entity], LocalBranches]
    read_environment: Callable[[Entity, str], dict]
    now: datetime
    note_unread: Callable[[str], None]


@dataclass(frozen=True)
class _ProjectReading:
    run_process: Callable[[ProcessRequest], ProcessRecord]
    reading: LeftoverReading
    project: Entity
    repository: Path


@dataclass(frozen=True)
class _Guards:
    run_live: bool
    locked: bool
    uncommitted: bool


MERGED_STATE = "merged"
NO_GUARD = _Guards(run_live=False, locked=False, uncommitted=False)


def _read_guards(project_reading: _ProjectReading, worktree: Worktree | None) -> _Guards:
    if worktree is None:
        return NO_GUARD
    reading = project_reading.reading
    return _Guards(
        run_live=is_run_live_on(reading.state_root, worktree.path, reading.is_alive),
        locked=worktree.locked,
        uncommitted=worktree.path.is_dir() and has_local_changes(project_reading.run_process, worktree.path),
    )


def _list_fetched_heads(project_reading: _ProjectReading, pull_requests: list[dict]) -> tuple[str, ...]:
    return tuple(
        pull_request["head_sha"]
        for pull_request in pull_requests
        if resolve_commit(project_reading.run_process, project_reading.repository, pull_request["head_sha"]) is not None
    )


def _fetch_held_bases(project_reading: _ProjectReading, pull_requests: list[dict]) -> tuple[str, ...]:
    run_process, project = project_reading.run_process, project_reading.project
    read_environment = functools.partial(project_reading.reading.read_environment, project)
    bases = dict.fromkeys(
        pull_request["base"] for pull_request in pull_requests if pull_request["state"] == MERGED_STATE
    )
    return tuple(
        locate_forge_branch(run_process, project, base, read_environment)
        for base in bases
        if find_remote_branch(
            run_process,
            RemoteBranch(repository=project_reading.repository, branch=base, environment=read_environment(CLI_KEY)),
        )
    )


def _is_held_by(project_reading: _ProjectReading, head: str, refs: tuple[str, ...]) -> bool:
    return holds_every_commit(
        project_reading.run_process,
        CommitsSearch(repository=project_reading.repository, head=head, refs=refs, on_the_remotes_too=True),
    )


def _has_reached_forge(project_reading: _ProjectReading, head: str, pull_requests: list[dict]) -> bool:
    heads = _list_fetched_heads(project_reading, pull_requests)
    return _is_held_by(project_reading, head, heads) or _is_held_by(
        project_reading, head, heads + _fetch_held_bases(project_reading, pull_requests)
    )


def _read_stale_branch(project_reading: _ProjectReading, worktrees: tuple[Worktree, ...], stale: dict) -> LeftoverFacts:
    head = read_branch_head(project_reading.run_process, project_reading.repository, stale["branch"])
    worktree = next((worktree for worktree in worktrees if worktree.branch == stale["branch"]), None)
    guards = _read_guards(project_reading, worktree)
    return LeftoverFacts(
        project=project_reading.project.name,
        branch=stale["branch"],
        worktree=None if worktree is None else str(worktree.path),
        head=head,
        reached_forge=_has_reached_forge(project_reading, head, stale["pull_requests"]),
        run_live=guards.run_live,
        locked=guards.locked,
        uncommitted=guards.uncommitted,
        main_checkout=worktree is worktrees[0],
    )


def _read_stale_worktree(project_reading: _ProjectReading, worktree: Worktree) -> LeftoverFacts:
    guards = _read_guards(project_reading, worktree)
    return LeftoverFacts(
        project=project_reading.project.name,
        branch=None,
        worktree=str(worktree.path),
        head=worktree.head,
        reached_forge=is_on_a_remote(project_reading.run_process, project_reading.repository, worktree.head),
        run_live=guards.run_live,
        locked=guards.locked,
        uncommitted=guards.uncommitted,
        main_checkout=False,
    )


def _read_stale_worktrees_alone(
    project_reading: _ProjectReading, stale_branches: tuple[str, ...]
) -> tuple[LeftoverFacts, ...]:
    reading = project_reading.reading
    stale_worktrees = read_stale_worktrees(
        project_reading.run_process,
        StaleWorktreesReading(
            repository=project_reading.repository,
            stale_branches=stale_branches,
            state_root=reading.state_root,
            is_alive=reading.is_alive,
        ),
    )
    return tuple(
        _read_stale_worktree(project_reading, stale_worktree.worktree)
        for stale_worktree in stale_worktrees
        if stale_worktree.reason != STALE_BRANCH
    )


def _read_project_leftovers(project_reading: _ProjectReading) -> tuple[LeftoverFacts | UnproposedBranchFacts, ...]:
    reading, project = project_reading.reading, project_reading.project
    local_branches = reading.read_local_branches(project)
    worktrees = list_worktrees(project_reading.run_process, project_reading.repository)
    branches = tuple(
        _read_stale_branch(project_reading, worktrees, stale)
        for stale in local_branches.stale
        if (project.name, stale["branch"]) not in reading.excluded_branches
    )
    alone = _read_stale_worktrees_alone(project_reading, tuple(stale["branch"] for stale in local_branches.stale))
    unproposed = read_unproposed_branches(
        project_reading.run_process,
        UnproposedBranchesReading(
            project=project,
            branches=local_branches.unproposed,
            worktrees=worktrees,
            excluded_branches=reading.excluded_branches,
            read_environment=reading.read_environment,
            now=reading.now,
        ),
    )
    return branches + alone + unproposed


def _read_readable_leftovers(project_reading: _ProjectReading) -> tuple[LeftoverFacts | UnproposedBranchFacts, ...]:
    try:
        return _read_project_leftovers(project_reading)
    except BrigadeError as failure:
        sys.stderr.write(f"brigade tick: the leftovers of {project_reading.project.name} skipped: {failure}\n")
        project_reading.reading.note_unread(project_reading.project.name)
        return ()


def read_leftovers(
    run_process: Callable[[ProcessRequest], ProcessRecord], reading: LeftoverReading
) -> tuple[LeftoverFacts | UnproposedBranchFacts, ...]:
    return tuple(
        leftover
        for project in reading.projects
        for leftover in _read_readable_leftovers(
            _ProjectReading(
                run_process=run_process,
                reading=reading,
                project=project,
                repository=Path(read_project_field(project, "PATH")),
            )
        )
    )
