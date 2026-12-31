import dataclasses

from brigade.forge_checks.count_pull_request_checks import PullRequestHead, count_pull_request_checks
from brigade.forge_checks.project_forge import ProjectForge
from brigade.runtime import Runtime
from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts

OPEN_PULL_REQUEST = "open"


def count_followed_checks(access: ProjectForge, pull_request: PullRequestFacts, runtime: Runtime) -> PullRequestFacts:
    if pull_request.state != OPEN_PULL_REQUEST:
        return pull_request
    counted = count_pull_request_checks(
        access,
        PullRequestHead(base=pull_request.base, commit=pull_request.head, updated_at=pull_request.updated_at),
        [{"name": check.name, "conclusion": check.conclusion} for check in pull_request.checks],
        runtime,
    )
    checks = tuple(CheckConclusion(name=check["name"], conclusion=check["conclusion"]) for check in counted)
    return dataclasses.replace(pull_request, checks=checks)
