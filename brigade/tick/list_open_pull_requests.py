from brigade.system.pull_request_facts import PullRequestFacts
from brigade.tick.build_snapshot import Snapshot

OPEN_PULL_REQUEST = "open"


def list_open_pull_requests(snapshot: Snapshot) -> tuple[tuple[str, PullRequestFacts], ...]:
    followed = [(wave.project, task.pull_request) for wave in snapshot.waves for task in wave.tasks]
    followed += [(milestone.project, milestone.pull_request) for milestone in snapshot.milestones]
    return tuple(
        (project, pull_request)
        for project, pull_request in followed
        if pull_request is not None and pull_request.state == OPEN_PULL_REQUEST
    )
