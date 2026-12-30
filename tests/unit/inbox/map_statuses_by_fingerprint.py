from datetime import datetime
from pathlib import Path

from brigade.inbox.read_inbox import read_inbox


def map_statuses_by_fingerprint(state_root: Path, now: datetime) -> dict[str, str]:
    return {signal.fingerprint: signal.status for signal in read_inbox(state_root, now)}
