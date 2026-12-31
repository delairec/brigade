from pathlib import Path

from brigade.git.describe_merge_command import describe_merge_command
from brigade.git.find_branch import find_branch
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration
from brigade.waves.is_plan_merged import is_plan_merged
from brigade.waves.name_plan_branch import name_plan_branch
from brigade.waves.recorded_plan import RecordedPlan

NOT_NAMED = None


def describe_plan_merge(runtime: Runtime, configuration: Configuration, plan: RecordedPlan) -> str | None:
    repository = Path(read_project_field(plan.project, "PATH"))
    branch = name_plan_branch(plan.request)
    if (
        is_on_a_forge(plan.project)
        or not find_branch(runtime.run_process, repository, branch)
        or is_plan_merged(runtime, configuration, plan)
    ):
        return NOT_NAMED
    return describe_merge_command(repository, branch)
