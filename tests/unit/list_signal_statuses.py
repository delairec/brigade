from datetime import datetime
from pathlib import Path

from brigade.inbox.read_inbox import read_inbox


def list_signal_statuses(state_root: Path, now: datetime) -> list[str]:
    return [f"{signal.kind} {signal.status}" for signal in read_inbox(state_root, now)]
