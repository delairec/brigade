import shutil
from pathlib import Path

NO_CANDIDATE = ()


def _search_beside(path: Path) -> tuple[str, ...]:
    gone = next((directory for directory in reversed(path.parents) if not directory.is_dir()), None)
    if gone is None:
        return NO_CANDIDATE
    beside = (sibling / path.relative_to(gone) for sibling in sorted(gone.parent.iterdir()))
    return tuple(str(candidate) for candidate in beside if shutil.which(str(candidate)) is not None)


def find_tool_candidates(path: str) -> tuple[str, ...]:
    try:
        return _search_beside(Path(path))
    except OSError:
        return NO_CANDIDATE
