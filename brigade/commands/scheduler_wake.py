import argparse

from brigade.command import WAKES_BY_ITSELF, Command
from brigade.ledger.tick_woken import TickWoken
from brigade.runtime import Runtime
from brigade.tick.wake_tick import BY_HAND, wake_tick

DOCUMENT_SCHEMA_VERSION = 1
WOKEN = "the tick is awake: a full tick runs at the next firing, five minutes at the latest"
ALREADY_AWAKE = "the tick is awake already: nothing changed"


def _render_text(document: dict) -> str:
    return WOKEN if document["woken"] else ALREADY_AWAKE


def scheduler_wake(request: argparse.Namespace, runtime: Runtime) -> dict:
    woken = wake_tick(runtime.paths, runtime.now, TickWoken(cause=BY_HAND, detail=None))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "woken": woken}


COMMAND = Command(
    path=("scheduler", "wake"),
    help="wake a sleeping tick: the next firing runs a full tick; an awake tick is left as it is",
    group_help="install what fires the tick, report it, and wake it",
    run=scheduler_wake,
    render_text=_render_text,
    wake=WAKES_BY_ITSELF,
)
