import argparse

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.errors import BrigadeError
from brigade.inbox.find_series_on_hold import find_series_on_hold
from brigade.inbox.find_signal import find_signal
from brigade.inbox.fingerprint_action_on_hold import ACTION_ON_HOLD_KIND
from brigade.inbox.inbox_locations import SHOWN_ID_LENGTH
from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.ledger.action_series import ActionSeries
from brigade.ledger.append_event import append_event
from brigade.ledger.describe_tick_action import describe_tick_action
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.runtime import Runtime

DOCUMENT_SCHEMA_VERSION = 1


def _render_text(document: dict) -> str:
    if document["changed"]:
        return f"the retry to {document['acted']} comes at the next tick"
    return f"the retry to {document['acted']} is already asked for, it comes at the next tick"


def _read_series(runtime: Runtime, signal: Signal) -> ActionSeries:
    shown = signal.id[:SHOWN_ID_LENGTH]
    if signal.kind != ACTION_ON_HOLD_KIND:
        raise BrigadeError(
            f"the signal {shown} is of the kind {signal.kind}:"
            f" only a signal of the kind {ACTION_ON_HOLD_KIND} is retried"
        )
    series = find_series_on_hold(runtime.read_ledger(runtime.paths.state_root).entries, signal.fingerprint)
    if series is None:
        raise BrigadeError(f"the action of the signal {shown} is on hold no more")
    return series


def inbox_retry(request: argparse.Namespace, runtime: Runtime) -> dict:
    signal = find_signal(read_inbox(runtime.paths.state_root, runtime.now), request.id)
    series = _read_series(runtime, signal)
    if not series.retry_requested:
        append_event(runtime.paths, runtime.now, TickActionRetryRequested(**series.acted.to_document()))
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "signal": signal.id,
        "acted": describe_tick_action(series.acted),
        "changed": not series.retry_requested,
    }


COMMAND = Command(
    path=("inbox", "retry"),
    help="ask for the retry at the next tick of the action on hold a signal tells",
    arguments=(Argument(("id",), {"help": "the id of the signal, 4 characters or more"}),),
    run=inbox_retry,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
