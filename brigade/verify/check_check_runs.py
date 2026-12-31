from brigade.system.is_conclusion_passing import is_conclusion_passing
from brigade.verify.judge_findings import judge_findings

NAME = "checks"


def check_check_runs(check_runs: list[dict]) -> dict:
    return judge_findings(
        NAME,
        [f"{run['name']}: {run['conclusion']}" for run in check_runs if not is_conclusion_passing(run["conclusion"])],
    )
