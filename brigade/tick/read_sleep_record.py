import json
from pathlib import Path

from brigade.tick.sleep_record import SleepRecord

AWAKE = SleepRecord()


def read_sleep_record(path: Path) -> SleepRecord:
    try:
        return SleepRecord.from_document(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return AWAKE
