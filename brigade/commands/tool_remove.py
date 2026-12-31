import argparse

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.errors import BrigadeError
from brigade.runtime import Runtime
from brigade.system.read_registered_tools import read_registered_tools
from brigade.system.write_registered_tool import write_registered_tool

DOCUMENT_SCHEMA_VERSION = 1
NO_PATH = None


def _render_text(document: dict) -> str:
    return f"removed {document['name']}, which was {document['path']}: the PATH is used in its place"


def tool_remove(request: argparse.Namespace, runtime: Runtime) -> dict:
    tools = read_registered_tools(runtime.paths.configuration_file)
    if request.name not in tools:
        raise BrigadeError(f"{request.name} is not a registered tool")
    write_registered_tool(runtime.paths, request.name, NO_PATH)
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "name": request.name, "path": tools[request.name]}


COMMAND = Command(
    path=("tool", "remove"),
    help="remove a registered tool, its name found on the PATH again",
    arguments=(Argument(("name",), {"help": "a name brigade tool list prints"}),),
    run=tool_remove,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
