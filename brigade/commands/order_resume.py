import argparse

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._describe_order_status import describe_order_status
from brigade.commands._equip_recipe_resolvers import equip_recipe_resolvers
from brigade.commands._locate_order_project import locate_order_project
from brigade.commands._resolve_order import resolve_order
from brigade.orders.change_order_status import change_order_status
from brigade.orders.find_parked_order_run import NO_PARKED_RUN, find_parked_order_run
from brigade.orders.read_order import read_order
from brigade.orders.relaunch_parked_order_run import relaunch_parked_order_run
from brigade.orders.require_playable_run import require_playable_run
from brigade.recipes.require_playable_recipe import require_playable_recipe
from brigade.runtime import Runtime

STATUS = "active"


def _render_text(document: dict) -> str:
    head = describe_order_status(document, "resumed")
    if document["run"] is NO_PARKED_RUN:
        return head
    return f"{head}; run {document['run']} relaunched"


def _require_playable_order(runtime: Runtime, name: str) -> None:
    order = read_order(runtime, name)
    parked_run = find_parked_order_run(runtime, order)
    resolvers = equip_recipe_resolvers(locate_order_project(runtime, order).path, runtime)
    if parked_run is NO_PARKED_RUN:
        require_playable_recipe(order.recipe, resolve_order(runtime, order).recipe, resolvers)
    else:
        require_playable_run(runtime, order, parked_run, resolvers)


def order_resume(request: argparse.Namespace, runtime: Runtime) -> dict:
    _require_playable_order(runtime, request.name)
    document = change_order_status(runtime, request.name, STATUS)
    return {**document, "run": relaunch_parked_order_run(runtime, request.name)}


COMMAND = Command(
    path=("order", "resume"),
    help="resume a paused order, which the tick runs again when due, and relaunch its parked run at its first undone"
    " step",
    arguments=(Argument(("name",), {"help": "the name of the ORDER entity"}),),
    run=order_resume,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
