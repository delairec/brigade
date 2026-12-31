from datetime import datetime

from brigade.forge_checks.check_creation_delay import CHECK_SUITE_CREATION_DELAY
from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import ProjectFacts


def is_awaiting_check_runs(pull_request: PullRequestFacts, project: ProjectFacts, now: datetime) -> bool:
    return (
        project.awaits_check_runs
        and not pull_request.checks
        and now - pull_request.updated_at < CHECK_SUITE_CREATION_DELAY
    )
