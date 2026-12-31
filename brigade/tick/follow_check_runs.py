from brigade.forge_checks.describe_counted_checks import describe_counted_checks
from brigade.forge_checks.is_check_run_counted import is_check_run_counted
from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.forge_checks.project_forge import ProjectForge
from brigade.forge_checks.read_check_rules import read_check_rules
from brigade.inbox.follow_missing_checks import follow_missing_checks
from brigade.inbox.follow_optional_checks import follow_optional_checks
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.is_conclusion_failing import is_conclusion_failing
from brigade.tick.actions import FollowCheckRuns


def _is_optional(access: ProjectForge, check_run: ObservedCheckRun, runtime: Runtime) -> bool:
    rules = read_check_rules(access, check_run.base or check_run.branch, runtime)
    return not is_check_run_counted(rules, check_run.name, check_run.conclusion)


def _describe_failure(project: str, failure: ObservedCheckRun) -> str:
    place = failure.branch if failure.pull_request is None else f"pull request {failure.pull_request}"
    return f"{project}: the optional check {failure.name} concluded {failure.conclusion} on {place}"


def _list_warnings(access: ProjectForge, runtime: Runtime) -> tuple[str, ...]:
    rules = read_check_rules(access, read_project_field(access.project, "MAIN"), runtime)
    return (describe_counted_checks(access.project),) if rules.counts_every_run else ()


def follow_check_runs(runtime: Runtime, access: ProjectForge, action: FollowCheckRuns) -> tuple[str, ...]:
    failures = tuple(
        check_run
        for check_run in action.observed
        if is_conclusion_failing(check_run.conclusion) and _is_optional(access, check_run, runtime)
    )
    follow_optional_checks(runtime, action.project, action.observed, failures)
    follow_missing_checks(runtime, action.project, action.never_started)
    lines = dict.fromkeys(_describe_failure(action.project, failure) for failure in failures)
    return (*_list_warnings(access, runtime), *lines)
