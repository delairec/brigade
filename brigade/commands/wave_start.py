import argparse
import functools

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._read_cli_login import read_cli_login
from brigade.commands._read_forge_environment import ForgeSlot, read_forge_environment
from brigade.registry.find_project import find_project
from brigade.registry.read_project_forge import read_project_forge
from brigade.registry.read_projects import read_projects
from brigade.runtime import Runtime
from brigade.system.read_configuration import CONFIGURATION_OPTIONAL, read_configuration
from brigade.waves.start_project_wave import WaveStart
from brigade.waves.start_project_waves import start_project_waves

DOCUMENT_SCHEMA_VERSION = 2


def _render_text(document: dict) -> str:
    return "\n".join(
        f"wave {wave['wave']} of @PROJECT.{wave['project']}: {', '.join(wave['tasks'])}" for wave in document["waves"]
    )


def wave_start(request: argparse.Namespace, runtime: Runtime) -> dict:
    configuration = read_configuration(runtime, CONFIGURATION_OPTIONAL)
    read_forge_name = functools.cache(lambda: read_project_forge(find_project(read_projects(runtime), request.project)))
    start = WaveStart(
        project=request.project,
        tasks=tuple(request.tasks),
        configuration=configuration,
        read_environment=functools.cache(
            lambda key: read_forge_environment(configuration, ForgeSlot(read_forge_name(), key), runtime)
        ),
        read_login=functools.cache(lambda: read_cli_login(configuration, read_forge_name(), runtime)),
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "waves": list(start_project_waves(runtime, start))}


COMMAND = Command(
    path=("wave", "start"),
    help="compose a wave of the project's startable tasks per milestone and start each on the branch of its milestone",
    group_help="start the waves of the projects, list, show and cancel them",
    arguments=(
        Argument(("project",), {"help": "the name of a registered PROJECT"}),
        Argument(
            ("--task",),
            {"action": "append", "default": [], "dest": "tasks", "help": "a task the wave takes, repeatable"},
        ),
    ),
    run=wave_start,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
