from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from brigade.git.timeouts import GIT_TIMEOUT_S
from brigade.system.run_process import ProcessRecord, ProcessRequest

DATE_OPENING = "@{"
DATE_CLOSING = "}"


def read_last_move(
    run_process: Callable[[ProcessRequest], ProcessRecord], repository: Path, branch: str
) -> datetime | None:
    record = run_process(
        ProcessRequest(
            argv=(
                "git",
                "reflog",
                "show",
                "-1",
                "--date=iso-strict",
                "--format=%gd",
                f"refs/heads/{branch}",
                "--",
            ),
            cwd=str(repository),
            timeout_s=GIT_TIMEOUT_S,
        )
    )
    entry = record.stdout.strip()
    if not entry:
        return None
    return datetime.fromisoformat(entry.rpartition(DATE_OPENING)[2].removesuffix(DATE_CLOSING))
