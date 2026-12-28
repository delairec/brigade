from datetime import datetime
from html import escape

from brigade.commands.tick import TICK_INTERVAL_S
from brigade.dashboard.format_short_instant import format_short_instant

SECONDS_PER_MINUTE = 60
MILLISECONDS_PER_SECOND = 1000
NO_SCHEDULER = ""
NO_BUTTON = ""
WAKE_ID = "wake-tick"
LOOKS_FOR_WORK = "looks for work at the next firing, five minutes at the latest."
WAKE_BUTTON = (
    f'<button type="button" id="{WAKE_ID}" data-post="/api/scheduler/wake"'
    f' data-done="brigade is awake: it {LOOKS_FOR_WORK}">Look for work now</button>'
)
WOKEN = (
    f'<p class="heartbeat" id="{WAKE_ID}" tabindex="-1">'
    '<span><span class="dot tone-done"></span><b>brigade is awake</b></span>'
    f"<span>It {LOOKS_FOR_WORK}</span></p>"
)
NO_TICK = '<p class="heartbeat"><span><span class="dot tone-off"></span><b>No tick recorded yet</b></span></p>'


def _render_liveness(document: dict) -> str:
    tone, word = ("failed", "stale") if document["stale"] else ("done", "alive")
    return f'<span><span class="dot tone-{tone}"></span><b>Tick {word}</b></span>'


def _render_last_tick(last_tick: dict, now: datetime) -> str:
    ts = escape(last_tick["ts"])
    ticked_at = datetime.fromisoformat(last_tick["ts"])
    minutes = int((now - ticked_at).total_seconds() // SECONDS_PER_MINUTE)
    return (
        f'<span class="num">last <time datetime="{ts}">{ticked_at:%H:%M:%SZ}</time>, {minutes} min ago</span>'
        f'<span class="num">{last_tick["duration_ms"] / MILLISECONDS_PER_SECOND:.1f} s'
        f" · {last_tick['actions_applied']} actions</span>"
    )


def _render_scheduler(document: dict) -> str:
    if "scheduler" not in document:
        return NO_SCHEDULER
    every = TICK_INTERVAL_S // SECONDS_PER_MINUTE
    return f'<span class="faint">{escape(document["scheduler"])} timer, every {every} min</span>'


def _render_asleep(asleep: dict) -> str:
    since = escape(asleep["since"])
    return (
        '<p class="heartbeat"><span><span class="dot tone-off"></span><b>Tick asleep</b></span>'
        f'<span class="num">since <time datetime="{since}">{format_short_instant(since)}</time></span></p>'
    )


def _render_awake(document: dict, now: datetime) -> str:
    return (
        f'<p class="heartbeat">{_render_liveness(document)}{_render_last_tick(document["last_tick"], now)}'
        f"{_render_scheduler(document)}</p>"
    )


def render_heartbeat(document: dict, now: datetime) -> str:
    if document["last_tick"] is None:
        return NO_TICK
    asleep = document["sleep"]["asleep"]
    button = NO_BUTTON if asleep is None else WAKE_BUTTON
    if document["stale"]:
        return f"{_render_awake(document, now)}{button}"
    if asleep is not None:
        return f"{_render_asleep(asleep)}{button}"
    if document["sleep"]["woken_at"] is not None:
        return WOKEN
    return _render_awake(document, now)
