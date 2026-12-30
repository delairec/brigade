from dataclasses import dataclass
from datetime import datetime

from brigade.forge_checks.check_creation_delay import CHECK_SUITE_CREATION_DELAY
from brigade.forge_checks.project_forge import ProjectForge
from brigade.forge_checks.read_check_rules import read_check_rules
from brigade.forge_checks.sort_check_runs import sort_check_runs
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.ask_running_jobs import RunningJobsQuery, ask_running_jobs
from brigade.system.missing_check import AWAITED, NOT_STARTED


@dataclass(frozen=True)
class PullRequestHead:
    base: str
    commit: str
    updated_at: datetime


def _is_check_still_to_come(access: ProjectForge, head: PullRequestHead, runtime: Runtime) -> bool:
    if runtime.now - head.updated_at < CHECK_SUITE_CREATION_DELAY:
        return True
    query = RunningJobsQuery(
        repository=read_project_field(access.project, "PATH"), commit=head.commit, environment=access.environment
    )
    return ask_running_jobs(access.forge, access.forge_name, query, runtime)


def count_pull_request_checks(
    access: ProjectForge, head: PullRequestHead, check_runs: list[dict], runtime: Runtime
) -> list[dict]:
    sorted_runs = sort_check_runs(check_runs, read_check_rules(access, head.base, runtime))
    counted = list(sorted_runs.required)
    if not sorted_runs.missing:
        return counted
    conclusion = AWAITED if _is_check_still_to_come(access, head, runtime) else NOT_STARTED
    return counted + [{"name": name, "conclusion": conclusion, "head": head.commit} for name in sorted_runs.missing]
