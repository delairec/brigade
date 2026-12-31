import json
from collections.abc import Callable
from pathlib import Path


def create_inbox_lines_reader(state_root: Path) -> Callable[[], list[dict]]:
    signals = state_root / "inbox" / "signals.jsonl"

    def read_lines() -> list[dict]:
        if not signals.is_file():
            return []
        return list(map(json.loads, signals.read_text(encoding="utf-8").splitlines()))

    return read_lines
