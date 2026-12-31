from brigade.system.list_linked_tools import list_linked_tools
from brigade.system.paths import Paths
from brigade.tick.commit_checks import CommitChecks
from brigade.tick.read_commit_checks import read_commit_checks

PASSED_EXIT_CODE = 0


def read_current_commit_checks(paths: Paths, project: str, commit: str) -> CommitChecks | None:
    kept = read_commit_checks(paths.state_root, project, commit)
    if kept is None or all(result.exit_code == PASSED_EXIT_CODE for result in kept.results):
        return kept
    return kept if kept.tools == list_linked_tools(paths) else None
