from pathlib import Path

from tests.unit.list_recorded_events import list_recorded_events


def list_recorded_actions(state_root: Path) -> list[str]:
    return [
        f"{event.name} {event.action}"
        for event in list_recorded_events(state_root)
        if event.name.startswith("tick.action_")
    ]
