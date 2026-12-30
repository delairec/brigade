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


def write_login_shells(paths: Paths) -> None:
    for name in LOGIN_SHELLS:
        program = shutil.which(name, path=paths.machine_search_path)
        if program is not None:
            written = paths.shell_directory / name
            content = LOGIN_SHELL.format(tools=shlex.quote(str(paths.tool_directory)), program=shlex.quote(program))
            write_text_atomically(written, content)
            written.chmod(EXECUTABLE)
