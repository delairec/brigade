from brigade.system.find_overridden_entry import find_overridden_entry
from brigade.system.registered_tool import RegisteredTool


def describe_registered_tool(tool: RegisteredTool, search_path: str) -> str:
    if not tool.found:
        return f"{tool.name} is not found at {tool.path}: the PATH is used in its place"
    overridden = find_overridden_entry(tool, search_path) or "nothing"
    return f"{tool.name} is {tool.path}, which overrides {overridden} on the PATH"
