import os
import shlex
import shutil

from brigade.system.paths import Paths
from brigade.system.write_text_atomically import write_text_atomically

LOGIN_SHELLS = ("zsh", "bash", "sh")
EXECUTABLE = 0o755
LOGIN_SHELL = """#!/bin/sh
BRIGADE_TOOLS={tools}
export BRIGADE_TOOLS
if [ "$1" = -lc ]; then
  command=$2
  shift 2
  exec {program} -lc 'PATH="$BRIGADE_TOOLS:$PATH"; export PATH; '"$command" "$@"
fi
exec {program} "$@"
"""


def _compose_login_shells(paths: Paths) -> dict[str, str]:
    search_path = f"{paths.tool_directory}{os.pathsep}{paths.machine_search_path}"
    tools = shlex.quote(str(paths.tool_directory))
    programs = {name: shutil.which(name, path=search_path) for name in LOGIN_SHELLS}
    return {
        name: LOGIN_SHELL.format(tools=tools, program=shlex.quote(program))
        for name, program in programs.items()
        if program is not None
    }


def write_login_shells(paths: Paths) -> None:
    directory = paths.shell_directory
    directory.mkdir(parents=True, exist_ok=True)
    standing = {entry.name: entry.read_bytes() for entry in directory.iterdir()}
    shells = _compose_login_shells(paths)
    for name in standing.keys() - shells.keys():
        (directory / name).unlink()
    for name, content in shells.items():
        if standing.get(name) != content.encode():
            write_text_atomically(directory / name, content, mode=EXECUTABLE)
