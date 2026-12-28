from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from brigade.git.timeouts import TREE_TIMEOUT_S
from brigade.system.run_process import ProcessRecord, ProcessRequest

EVERY_REMOTE_BRANCH = "--remotes"
FOUND_BY_ITS_PATCH = "- "


@dataclass(frozen=True)
class CommitsSearch:
    repository: Path
    head: str
    refs: tuple[str, ...]
    on_the_remotes_too: bool = False


def _run_git(
    run_process: Callable[[ProcessRequest], ProcessRecord], search: CommitsSearch, arguments: tuple[str, ...]
) -> list[str]:
    record = run_process(ProcessRequest(argv=("git", *arguments), cwd=str(search.repository), timeout_s=TREE_TIMEOUT_S))
    return record.stdout.splitlines()


def holds_every_commit(run_process: Callable[[ProcessRequest], ProcessRecord], search: CommitsSearch) -> bool:
    remotes = (EVERY_REMOTE_BRANCH,) if search.on_the_remotes_too else ()
    outside = _run_git(run_process, search, ("rev-list", search.head, "--not", *search.refs, *remotes))
    marked = {line for ref in search.refs for line in _run_git(run_process, search, ("cherry", ref, search.head))}
    return all(f"{FOUND_BY_ITS_PATCH}{commit}" in marked for commit in outside)
