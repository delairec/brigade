from brigade.tick.rest import NOTHING_LEFT, USER_ALONE

REASONS = {NOTHING_LEFT: "with nothing left", USER_ALONE: "awaiting you alone"}


def _render_asleep(asleep: dict) -> list[str]:
    return [
        f"asleep     since {asleep['since']}, after {asleep['count']} ticks {REASONS[asleep['reason']]}",
        *(f"awaits     {awaited['act']}" for awaited in asleep["awaits"]),
        f"wake       {asleep['wake']}",
    ]


def render_sleep_lines(document: dict) -> list[str]:
    asleep = [] if document["asleep"] is None else _render_asleep(document["asleep"])
    unwatched = [
        f"unwatched  {failure['project']} since {failure['since']}: {failure['error']}"
        for failure in document["watch_failures"]
    ]
    return asleep + unwatched
