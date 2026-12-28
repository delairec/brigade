import argparse
import dataclasses
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from brigade.collecting.collect_document import Collection, CollectionRequest, collect_document
from brigade.collecting.collector_environment import CollectorInputs
from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._equip_collector import equip_collector
from brigade.commands._equip_preflight import equip_preflight
from brigade.commands._equip_recipe_resolvers import equip_recipe_resolvers
from brigade.commands._equip_study import equip_study
from brigade.commands._find_study_project import find_study_project
from brigade.commands._locate_preflights import locate_preflights
from brigade.commands._resolve_order import ResolvedOrder, resolve_order
from brigade.commands.run_start import run as launch_run
from brigade.corpus.read_entities import Entity
from brigade.errors import EntityNotDefined
from brigade.orders.convert_order import Order
from brigade.orders.dismiss_recipe_signals import dismiss_recipe_signals
from brigade.orders.find_parked_order_run import NO_PARKED_RUN, find_parked_order_run
from brigade.orders.park_order import park_order
from brigade.orders.read_order import read_order
from brigade.orders.read_order_run import read_order_run
from brigade.orders.require_playable_run import require_playable_run
from brigade.orders.start_order_run import start_order_run
from brigade.preflights.run_preflight import PreflightOutcome, PreflightRun, run_preflight
from brigade.recipes.create_collect_performer import create_collect_performer
from brigade.recipes.create_command_performer import create_command_performer
from brigade.recipes.create_gate_performer import create_gate_performer
from brigade.recipes.create_judge_performer import create_judge_performer
from brigade.recipes.create_output_performer import create_output_performer
from brigade.recipes.hand_result import ResultHandoff, hand_result
from brigade.recipes.keep_result import keep_result
from brigade.recipes.require_playable_recipe import require_playable_recipe
from brigade.recipes.run_order import DONE, StepPerformer, run_order
from brigade.registry.require_operational_corpus import require_operational_corpus
from brigade.runs.create_run_id import create_run_id
from brigade.runs.run_locations import RUNS_DIRECTORY
from brigade.runtime import Runtime
from brigade.studies.describe_milestone_report import NAME as MILESTONE_REPORT
from brigade.studies.describe_task_report import NAME as TASK_REPORT
from brigade.studies.read_study import Study, read_study
from brigade.studies.read_study_of_run import read_study_of_run
from brigade.studies.run_study import run_study
from brigade.system.collector_places import locate_collectors

DOCUMENT_SCHEMA_VERSION = 1
PARKED_EXIT_CODE = 1
PARAM_SEPARATOR = "="
PROJECT_VALUE = "project"
COLLECTOR_KIND = "collector"
BEGINNING = date(1970, 1, 1)
STUDY_KEY = "study"
REPORTS = (MILESTONE_REPORT, TASK_REPORT)


def _render_text(document: dict) -> str:
    head = f"@ORDER.{document['order']} run {document['run']} {document['state']}"
    if document["state"] == DONE:
        return head
    return f"{head} at {document['step']}: {document['reason']}"


def _decide_exit_code(document: dict) -> int:
    return 0 if document["state"] == DONE else PARKED_EXIT_CODE


def _start_new_run(runtime: Runtime, order: Order, recipe: dict) -> str:
    run_id = create_run_id(runtime.now)
    start_order_run(runtime, order, recipe, run_id)
    dismiss_recipe_signals(runtime, order.name)
    return run_id


def _read_values(order: Order) -> dict[str, str | None]:
    return {**dict(param.partition(PARAM_SEPARATOR)[::2] for param in order.params), PROJECT_VALUE: order.project}


def _run_gate(name: str, parameters: Mapping[str, str], project: Path, runtime: Runtime) -> PreflightOutcome:
    run = PreflightRun(
        name=name,
        project=project,
        parameters=dict(parameters),
        equipment=equip_collector(project, runtime),
        preflights=locate_preflights(project, runtime),
        plugins=equip_preflight(runtime),
    )
    return run_preflight(run, runtime)


def _equip_collect(project: Path, runtime: Runtime) -> Callable[[str, Mapping[str, str], Path], Collection]:
    def collect(name: str, parameters: Mapping[str, str], place: Path) -> Collection:
        collector = runtime.resolve_plugin(COLLECTOR_KIND, name, places=locate_collectors(project, runtime.paths))
        request = CollectionRequest(
            inputs=CollectorInputs(project=project, since=BEGINNING, parameters=dict(parameters)),
            refresh=False,
            equipment=equip_collector(project, runtime),
        )
        place_paths = dataclasses.replace(runtime.paths, run_directory=place)
        return collect_document(collector, request, dataclasses.replace(runtime, paths=place_paths))

    return collect


def _equip_output(order: Order, project: Entity | None, run_id: str, runtime: Runtime) -> StepPerformer:
    def hand(output: str, answer: Path) -> dict:
        handoff = ResultHandoff(
            runtime=runtime,
            order=order.name,
            project=order.project,
            output=output,
            run_id=run_id,
            run_directory=answer.parent,
            equipment=equip_study(project, runtime),
        )
        return hand_result(handoff)

    return create_output_performer(
        lambda result: keep_result(runtime, order.name, result), hand, order.output, _read_values(order)
    )


def _take_run(runtime: Runtime, request: argparse.Namespace, resolved: ResolvedOrder) -> str:
    if request.run_id is not None:
        return request.run_id
    resolvers = equip_recipe_resolvers(resolved.project, runtime)
    parked_run = find_parked_order_run(runtime, resolved.order)
    if parked_run is NO_PARKED_RUN:
        require_playable_recipe(resolved.order.recipe, resolved.recipe, resolvers)
        return _start_new_run(runtime, resolved.order, resolved.recipe)
    require_playable_run(runtime, resolved.order, parked_run, resolvers)
    return parked_run


def _read_study_of_request(request: argparse.Namespace, runtime: Runtime) -> Study:
    if request.run_id is None:
        return read_study(runtime, request.name)
    return read_study_of_run(runtime, runtime.paths.state_root / RUNS_DIRECTORY / request.run_id)


def _run_study_order(request: argparse.Namespace, runtime: Runtime) -> dict:
    study = _read_study_of_request(request, runtime)
    equipment = equip_study(find_study_project(study, runtime), runtime)
    ran = run_study(runtime, study, equipment, request.run_id)
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "order": ran.pop(STUDY_KEY), **ran}


def order_run(request: argparse.Namespace, runtime: Runtime) -> dict:
    require_operational_corpus(runtime.paths)
    if request.name in REPORTS:
        return _run_study_order(request, runtime)
    try:
        resolved = resolve_order(runtime, read_order(runtime, request.name))
    except EntityNotDefined:
        return _run_study_order(request, runtime)
    order, project_entity, project = resolved.order, resolved.project_entity, resolved.project
    run_id = _take_run(runtime, request, resolved)
    run = read_order_run(runtime, run_id)
    values = _read_values(order)
    performers = {
        "collect": create_collect_performer(_equip_collect(project, runtime), values),
        "command": create_command_performer(runtime.run_process, project, values),
        "gate": create_gate_performer(lambda name, parameters: _run_gate(name, parameters, project, runtime), values),
        "judge": create_judge_performer(lambda request: launch_run(request, runtime)),
        "output": _equip_output(order, project_entity, run_id, runtime),
    }
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, **run_order(runtime, run, performers, park_order)}


COMMAND = Command(
    path=("order", "run"),
    help="run an order: the steps of its recipe; resume it at its first undone step where it parked",
    arguments=(
        Argument(("name",), {"help": "the name of the ORDER entity"}),
        Argument(("--run-id",), {"help": argparse.SUPPRESS}),
    ),
    run=order_run,
    render_text=_render_text,
    decide_exit_code=_decide_exit_code,
    wake=WAKES_ONCE_RUN,
)
