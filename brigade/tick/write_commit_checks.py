from pathlib import Path

from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.commit_checks import CommitChecks
from brigade.tick.locate_commit_check_record import locate_commit_check_record

DOCUMENT_SCHEMA_VERSION = 1


def write_commit_checks(state_root: Path, checks: CommitChecks) -> None:
    write_json_atomically(
        locate_commit_check_record(state_root, checks.project, checks.commit),
        {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "project": checks.project,
            "commit": checks.commit,
            "checks": [{"command": result.command, "exit_code": result.exit_code} for result in checks.results],
            "tools": [tool.to_document() for tool in checks.tools],
        },
    )
