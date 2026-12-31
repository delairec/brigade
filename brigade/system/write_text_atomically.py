import os
import tempfile
from pathlib import Path

from brigade.errors import CannotWrite

OWNER_ALONE = 0o600


def _fill(descriptor: int, content: str, mode: int) -> None:
    with os.fdopen(descriptor, "w", encoding="utf-8") as temporary_file:
        os.fchmod(temporary_file.fileno(), mode)
        temporary_file.write(content)
        temporary_file.flush()
        os.fsync(temporary_file.fileno())


def write_text_atomically(path: Path, content: str, mode: int = OWNER_ALONE) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise CannotWrite(error.filename or path.parent, error) from error
    try:
        descriptor, temporary_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    except OSError as error:
        raise CannotWrite(path, error) from error
    try:
        _fill(descriptor, content, mode)
        Path(temporary_name).replace(path)
    except OSError as error:
        raise CannotWrite(path, error) from error
    finally:
        Path(temporary_name).unlink(missing_ok=True)
