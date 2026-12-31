from collections.abc import Callable

from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.runtime import Runtime


def _describe_listed_runs(request: dict, answer: dict) -> tuple[ObservedCheckRun, ...]:
    return tuple(
        ObservedCheckRun(
            repository=request["repository"],
            pull_request=check_run["pull_request"],
            branch=check_run["branch"],
            base=check_run.get("base"),
            head=check_run["head"],
            name=check_run["name"],
            conclusion=check_run["conclusion"],
            completed_at=check_run.get("completed_at"),
        )
        for check_run in answer["check_runs"]
    )


def _describe_found_checks(request: dict, answer: dict) -> tuple[ObservedCheckRun, ...]:
    pull_request = answer["pull_request"]
    if pull_request is None:
        return ()
    return tuple(
        ObservedCheckRun(
            repository=request["repository"],
            pull_request=pull_request["number"],
            branch=request["branch"],
            base=pull_request["base"],
            head=pull_request["head"],
            name=check["name"],
            conclusion=check["conclusion"],
            completed_at=check.get("completed_at"),
        )
        for check in pull_request["checks"]
    )


DESCRIPTIONS = {"list_check_runs": _describe_listed_runs, "find_pull_request": _describe_found_checks}


class CheckRunsObserver:
    def __init__(self, forge: object, observed: dict[ObservedCheckRun, None]):
        self.forge = forge
        self.observed = observed

    def _observe(self, ask: Callable[[dict, Runtime], dict], describe: Callable) -> Callable[[dict, Runtime], dict]:
        def ask_and_note(request: dict, runtime: Runtime) -> dict:
            answer = ask(request, runtime)
            self.observed.update(dict.fromkeys(describe(request, answer)))
            return answer

        return ask_and_note

    def __getattr__(self, operation: str):
        ask = getattr(self.forge, operation)
        if operation not in DESCRIPTIONS:
            return ask
        return self._observe(ask, DESCRIPTIONS[operation])
