from pathlib import Path

from brigade.system.hold_lock import hold_lock
from brigade.system.paths import Paths
from brigade.system.refuse_failed_write import refuse_failed_write
from brigade.system.write_login_shells import write_login_shells

LINKS_LOCK = "tools.lock"
STAGED_LINK_PREFIX = ".tool-"


def _link(directory: Path, name: str, path: str) -> None:
    staged = directory.parent / f"{STAGED_LINK_PREFIX}{name}"
    staged.unlink(missing_ok=True)
    staged.symlink_to(path)
    staged.replace(directory / name)


def link_registered_tools(paths: Paths, tools: dict[str, str]) -> None:
    directory = paths.tool_directory
    if not tools and not directory.exists():
        return
    with hold_lock(paths.lock_directory / LINKS_LOCK), refuse_failed_write(directory):
        directory.mkdir(parents=True, exist_ok=True)
        linked = {entry.name: str(entry.readlink()) for entry in directory.iterdir()}
        for name in linked.keys() - tools.keys():
            (directory / name).unlink()
        for name, path in tools.items():
            if linked.get(name) != path:
                _link(directory, name, path)
        write_login_shells(paths)
