import shutil

from brigade.system.paths import Paths
from brigade.system.registered_tool import RegisteredTool

NO_TOOL_LINKED = ()


def list_linked_tools(paths: Paths) -> tuple[RegisteredTool, ...]:
    if not paths.tool_directory.is_dir():
        return NO_TOOL_LINKED
    return tuple(
        RegisteredTool(name=link.name, path=str(link.readlink()), found=shutil.which(str(link)) is not None)
        for link in sorted(paths.tool_directory.iterdir())
    )
