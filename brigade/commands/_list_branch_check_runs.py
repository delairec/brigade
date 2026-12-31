import functools
from collections.abc import Callable

from brigade.commands._equip_project_forge import equip_project_forge
from brigade.corpus.read_entities import Entity
from brigade.forge_checks.count_branch_check_runs import count_branch_check_runs
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration

NO_CHECK_RUN = []


def list_branch_check_runs(
    runtime: Runtime, configuration: Configuration, project: Entity
) -> Callable[[str, str], list[dict]]:
    if not is_on_a_forge(project):
        return lambda repository, branch: NO_CHECK_RUN
    equip = functools.cache(equip_project_forge(runtime, configuration))
    return lambda repository, branch: count_branch_check_runs(equip(project), branch, runtime)
