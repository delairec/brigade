from dataclasses import dataclass

from brigade.forge_checks.check_rules import CheckRules
from brigade.forge_checks.is_check_run_counted import is_check_run_counted


@dataclass(frozen=True)
class SortedCheckRuns:
    required: tuple[dict, ...]
    optional: tuple[dict, ...]
    missing: tuple[str, ...]


def _is_required(check_run: dict, rules: CheckRules) -> bool:
    return is_check_run_counted(rules, check_run["name"], check_run["conclusion"])


def sort_check_runs(check_runs: list[dict], rules: CheckRules) -> SortedCheckRuns:
    names = {check_run["name"] for check_run in check_runs}
    return SortedCheckRuns(
        required=tuple(check_run for check_run in check_runs if _is_required(check_run, rules)),
        optional=tuple(check_run for check_run in check_runs if not _is_required(check_run, rules)),
        missing=tuple(name for name in rules.required if name not in names),
    )
