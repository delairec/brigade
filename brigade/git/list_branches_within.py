from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from brigade.git.timeouts import TREE_TIMEOUT_S
from brigade.system.run_process import ProcessRecord, ProcessRequest

FIELD_SEPARATOR = " "
HEAD_AND_NAME = "%(objectname) %(refname:lstrip=2)"


@dataclass(frozen=True)
class LocalBranch:
    name: str
    head: str


def list_branches_within(
    run_process: Callable[[ProcessRequest], ProcessRecord], repository: Path, ref: str
) -> tuple[LocalBranch, ...]:
    record = run_process(
        ProcessRequest(
            argv=("git", "for-each-ref", "--merged", ref, f"--format={HEAD_AND_NAME}", "refs/heads"),
            cwd=str(repository),
            timeout_s=TREE_TIMEOUT_S,
        )
    )
    listed = (line.split(FIELD_SEPARATOR, 1) for line in record.stdout.splitlines())
    return tuple(LocalBranch(name=name, head=head) for head, name in listed)
