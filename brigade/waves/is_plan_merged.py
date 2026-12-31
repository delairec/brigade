import argparse

from brigade.corpus.prepare_registered_tree import prepare_registered_tree
from brigade.corpus.read_entity import read_entity
from brigade.errors import EntityNotDefined
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration
from brigade.waves.recorded_plan import RecordedPlan

MILESTONE_TYPE = "MILESTONE"


def is_plan_merged(runtime: Runtime, configuration: Configuration, plan: RecordedPlan) -> bool:
    main = argparse.Namespace(ref=read_project_field(plan.project, "MAIN"), worktree=None)
    tree = prepare_registered_tree(plan.project, main, configuration, runtime)
    try:
        read_entity(runtime.run_process, tree.root, MILESTONE_TYPE, plan.milestone)
    except EntityNotDefined:
        return False
    return True
