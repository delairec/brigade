from pathlib import Path

from brigade.ledger.read_ledger import read_ledger


def list_recorded_events(state_root: Path) -> list:
    return [entry.event for entry in read_ledger(state_root).entries]
