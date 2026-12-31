import shutil

from brigade.system.paths import Paths
from brigade.system.read_registered_tools import read_registered_tools
from brigade.system.registered_tool import RegisteredTool


def list_registered_tools(paths: Paths) -> tuple[RegisteredTool, ...]:
    return tuple(
        RegisteredTool(name=name, path=path, found=shutil.which(path) is not None)
        for name, path in read_registered_tools(paths.configuration_file).items()
    )
