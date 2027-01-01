import sys

from brigade.corpus.read_entities import Entity, read_entities
from brigade.errors import BrigadeError
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration
from brigade.tick.plan_to_merge import PlanToMerge
from brigade.waves.describe_plan_merge import describe_plan_merge
from brigade.waves.describe_request import describe_request
from brigade.waves.recorded_plan import RecordedPlan

REQUEST_TYPE = "REQUEST"
PLANNED = "STATUS==planned"
NOT_NAMED = None


def _describe_readable_plan_merge(runtime: Runtime, configuration: Configuration, plan: RecordedPlan) -> str | None:
    try:
        return describe_plan_merge(runtime, configuration, plan)
    except BrigadeError as failure:
        sys.stderr.write(f"brigade tick: the plan of @{REQUEST_TYPE}.{plan.request} skipped: {failure}\n")
        return NOT_NAMED


def read_plans_to_merge(
    runtime: Runtime, configuration: Configuration, projects: tuple[Entity, ...]
) -> tuple[PlanToMerge, ...]:
    without_a_forge = {project.name: project for project in projects if not is_on_a_forge(project)}
    if not without_a_forge:
        return ()
    requests = map(
        describe_request, read_entities(runtime.run_process, runtime.paths.config_root, REQUEST_TYPE, PLANNED)
    )
    plans = [
        RecordedPlan(
            project=without_a_forge[request["project"]], request=request["name"], milestone=request["milestone"]
        )
        for request in requests
        if request["project"] in without_a_forge
    ]
    commands = [(plan.project.name, _describe_readable_plan_merge(runtime, configuration, plan)) for plan in plans]
    return tuple(
        PlanToMerge(project=project, merge_command=command) for project, command in commands if command is not None
    )
