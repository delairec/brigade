import argparse

from brigade.command import Command
from brigade.runtime import Runtime
from brigade.system.find_overridden_entry import find_overridden_entry
from brigade.system.list_registered_tools import list_registered_tools
from brigade.system.registered_tool import RegisteredTool
from brigade.system.render_table import render_table

DOCUMENT_SCHEMA_VERSION = 1
HEADINGS = ("name", "path", "state", "overrides")
STATES = {True: "found", False: "not found"}
NOTHING = "-"


def _list_cells(tool: dict) -> tuple[str, ...]:
    return (tool["name"], tool["path"], STATES[tool["found"]], tool["overrides"] or NOTHING)


def _render_text(document: dict) -> str:
    if not document["tools"]:
        return "no tool registered"
    return render_table(HEADINGS, [_list_cells(tool) for tool in document["tools"]])


def _describe(tool: RegisteredTool, search_path: str) -> dict:
    return {**tool.to_document(), "overrides": find_overridden_entry(tool, search_path)}


def tool_list(_request: argparse.Namespace, runtime: Runtime) -> dict:
    search_path = runtime.paths.machine_search_path
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "tools": [_describe(tool, search_path) for tool in list_registered_tools(runtime.paths)],
    }


COMMAND = Command(
    path=("tool", "list"),
    help="list the registered tools, each with whether its path is found and what it overrides on the PATH",
    run=tool_list,
    render_text=_render_text,
)
