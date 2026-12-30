import shutil

from brigade.system.registered_tool import RegisteredTool

NOTHING_OVERRIDDEN = None


def find_overridden_entry(tool: RegisteredTool, search_path: str) -> str | None:
    if not tool.found:
        return NOTHING_OVERRIDDEN
    entry = shutil.which(tool.name, path=search_path)
    return NOTHING_OVERRIDDEN if entry == tool.path else entry
