from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from brigade.git.timeouts import TREE_TIMEOUT_S
from brigade.system.run_process import ProcessRecord, ProcessRequest

HEADS_PREFIX = "refs/heads/"


@dataclass(frozen=True)
class RemoteReading:
    repository: Path
    remote: str
    environment: dict


def read_branch_commits(
    run_process: Callable[[ProcessRequest], ProcessRecord], reading: RemoteReading
) -> dict[str, str]:
    record = run_process(
        ProcessRequest(
            argv=("git", "ls-remote", "--quiet", "--heads", reading.remote),
            cwd=str(reading.repository),
            timeout_s=TREE_TIMEOUT_S,
            environment=reading.environment,
        )
    )
    listed = (line.split("\t") for line in record.stdout.splitlines())
    return {ref.removeprefix(HEADS_PREFIX): commit for commit, ref in listed}
