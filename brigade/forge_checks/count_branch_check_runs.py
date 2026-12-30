from datetime import datetime

from brigade.forge_checks.count_pull_request_checks import PullRequestHead, count_pull_request_checks
from brigade.forge_checks.project_forge import ProjectForge
from brigade.forge_checks.read_check_rules import read_check_rules
from brigade.forge_checks.sort_check_runs import sort_check_runs
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.ask_check_runs import CheckRunsQuery, CheckRunsReading, ask_check_runs

NO_CHECK_RUN = []


def _ask_check_runs_of_the_branch(access: ProjectForge, branch: str, runtime: Runtime) -> CheckRunsReading:
    query = CheckRunsQuery(
        repository=read_project_field(access.project, "PATH"), branch=branch, environment=access.environment
    )
    reading = ask_check_runs(access.forge, access.forge_name, query, runtime)
    return CheckRunsReading(
        check_runs=[check_run for check_run in reading.check_runs if check_run["branch"] == branch],
        pull_requests=[pull_request for pull_request in reading.pull_requests if pull_request["branch"] == branch],
    )


def _count_on_its_pull_request(
    access: ProjectForge, pull_request: dict, check_runs: list[dict], runtime: Runtime
) -> list[dict]:
    head = PullRequestHead(
        base=pull_request["base"],
        commit=pull_request["head"],
        updated_at=datetime.fromisoformat(pull_request["updated_at"]),
    )
    of_pull_request = [check_run for check_run in check_runs if check_run["pull_request"] == pull_request["number"]]
    return count_pull_request_checks(access, head, of_pull_request, runtime)


def count_branch_check_runs(access: ProjectForge, branch: str, runtime: Runtime) -> list[dict]:
    reading = _ask_check_runs_of_the_branch(access, branch, runtime)
    proposed = {pull_request["head"] for pull_request in reading.pull_requests}
    unproposed = [check_run for check_run in reading.check_runs if check_run["head"] not in proposed]
    sorted_runs = sort_check_runs(unproposed, read_check_rules(access, branch, runtime))
    return [
        *(
            counted
            for pull_request in reading.pull_requests
            for counted in _count_on_its_pull_request(access, pull_request, reading.check_runs, runtime)
        ),
        *(NO_CHECK_RUN if sorted_runs.missing else sorted_runs.required),
    ]
