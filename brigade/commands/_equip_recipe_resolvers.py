from pathlib import Path

from brigade.commands._locate_preflights import locate_preflights
from brigade.preflights.find_preflight import find_preflight
from brigade.recipes.lint_recipe import RecipeResolvers
from brigade.recipes.resolve_output import resolve_output
from brigade.runs.plan_run import SHIPPED_PROCEDURES
from brigade.runs.resolve_procedure import ProcedureDirectories, resolve_procedure
from brigade.runtime import Runtime
from brigade.system.collector_places import locate_collectors
from brigade.system.parse_configuration import SLOTS, Configuration
from brigade.system.read_configuration import CONFIGURATION_OPTIONAL, read_configuration
from brigade.system.resolve_plugin import COLLECTOR_KIND

CLIENT_KIND = "client"
EXECUTABLE_ATTRIBUTE = "EXECUTABLE"


def _read_client_binary(configuration: Configuration, runtime: Runtime) -> str | None:
    if configuration.client is None:
        return None
    return getattr(runtime.resolve_plugin(CLIENT_KIND, configuration.client), EXECUTABLE_ATTRIBUTE, None)


def equip_recipe_resolvers(project: Path, runtime: Runtime) -> RecipeResolvers:
    configuration = read_configuration(runtime, CONFIGURATION_OPTIONAL)
    directories = ProcedureDirectories(shipped=SHIPPED_PROCEDURES, instructions=configuration.instructions)
    return RecipeResolvers(
        resolve_collector=lambda name: runtime.resolve_plugin(
            COLLECTOR_KIND, name, places=locate_collectors(project, runtime.paths)
        ),
        resolve_preflight=lambda name: find_preflight(name, locate_preflights(project, runtime)),
        resolve_output=lambda name: resolve_output(name, runtime.paths.executable_search_path),
        resolve_procedure=lambda name: resolve_procedure(name, directories),
        slots=SLOTS,
        client_binary=_read_client_binary(configuration, runtime),
    )
