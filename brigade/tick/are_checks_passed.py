from datetime import datetime

from brigade.system.is_conclusion_passing import is_conclusion_passing
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import ProjectFacts
from brigade.tick.is_awaiting_check_runs import is_awaiting_check_runs


def are_checks_passed(pull_request: PullRequestFacts, project: ProjectFacts, now: datetime) -> bool:
    return not is_awaiting_check_runs(pull_request, project, now) and all(
        is_conclusion_passing(check.conclusion) for check in pull_request.checks
    )
