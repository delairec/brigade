from datetime import datetime, timedelta

from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import ProjectFacts

CHECK_SUITE_CREATION_DELAY = timedelta(minutes=1)


def is_awaiting_check_runs(pull_request: PullRequestFacts, project: ProjectFacts, now: datetime) -> bool:
    return (
        project.awaits_check_runs
        and not pull_request.checks
        and now - pull_request.updated_at < CHECK_SUITE_CREATION_DELAY
    )
