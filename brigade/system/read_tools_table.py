from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.is_tool_name import is_tool_name
from brigade.system.name_toml_type import name_toml_type

TOOLS_KEY = "tools"


def _find_problem(name: str, tool: object) -> str | None:
    if not is_tool_name(name):
        return "names no program: a name holds no / and opens on no -,"
    if not isinstance(tool, str):
        return f"is {name_toml_type(tool)}, not a string,"
    if not Path(tool).is_absolute():
        return f"is {tool}, not an absolute path,"
    return None


def read_tools_table(document: dict, path: Path) -> dict[str, str]:
    table = document.get(TOOLS_KEY, {})
    if not isinstance(table, dict):
        raise BrigadeError(f"{TOOLS_KEY} is {name_toml_type(table)}, not a table, in {path}")
    for name, tool in table.items():
        problem = _find_problem(name, tool)
        if problem is not None:
            raise BrigadeError(f"{TOOLS_KEY}.{name} {problem} in {path}")
    return dict(table)
