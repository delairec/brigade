import json
from datetime import datetime
from pathlib import Path

from brigade.system.validate_document import DocumentInvalid, validate_document
from brigade.tick.tasks_not_launched import TASKS_NOT_LAUNCHED_SHAPE, TasksNotLaunched

NO_READING = None


def read_tasks_not_launched(path: Path) -> TasksNotLaunched | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        validate_document(document, TASKS_NOT_LAUNCHED_SHAPE)
        datetime.fromisoformat(document["ts"])
    except (OSError, ValueError, DocumentInvalid):
        return NO_READING
    return TasksNotLaunched.from_document(document)
