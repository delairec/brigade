from datetime import datetime

from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import ProjectFacts
from brigade.tick.is_awaiting_check_runs import is_awaiting_check_runs

SUCCESSFUL_CHECK = "success"


def are_checks_passed(pull_request: PullRequestFacts, project: ProjectFacts, now: datetime) -> bool:
    return not is_awaiting_check_runs(pull_request, project, now) and all(
        check.conclusion == SUCCESSFUL_CHECK for check in pull_request.checks
    )
