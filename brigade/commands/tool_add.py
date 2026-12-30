import argparse
import os
import shutil
from pathlib import Path

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.errors import BrigadeError
from brigade.runtime import Runtime
from brigade.system.is_tool_name import is_tool_name
from brigade.system.write_registered_tool import write_registered_tool

DOCUMENT_SCHEMA_VERSION = 1


def _render_text(document: dict) -> str:
    return f"registered {document['name']} at {document['path']}"


def _find_on_the_path(name: str, search_path: str) -> str:
    found = shutil.which(name, path=search_path)
    if found is None:
        raise BrigadeError(f"{name} is found nowhere on the PATH: give its path")
    return os.path.normpath(Path.cwd() / found)


def _read_given_path(given: str) -> str:
    path = os.path.normpath(Path.cwd() / given)
    if shutil.which(path) is None:
        raise BrigadeError(f"{path} is no executable file")
    return path


def tool_add(request: argparse.Namespace, runtime: Runtime) -> dict:
    if not is_tool_name(request.name):
        raise BrigadeError(f"{request.name} names no program: a name holds no / and opens on no -")
    if request.path is None:
        path = _find_on_the_path(request.name, runtime.paths.machine_search_path)
    else:
        path = _read_given_path(request.path)
    write_registered_tool(runtime.paths, request.name, path)
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "name": request.name, "path": path}


COMMAND = Command(
    path=("tool", "add"),
    help="register the program a name stands for, ahead of the PATH",
    group_help="register the programs brigade and its agents find before the PATH, and list or remove them",
    arguments=(
        Argument(("name",), {"help": "the name the program is called by, such as node"}),
        Argument(
            ("path",),
            {"nargs": "?", "help": "the program; without it, the one the PATH of this terminal finds"},
        ),
    ),
    run=tool_add,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
