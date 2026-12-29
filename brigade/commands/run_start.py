import argparse
import dataclasses
import functools

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._read_forge_environment import ForgeSlot, read_forge_environment
from brigade.ledger.read_ledger import read_ledger
from brigade.registry.read_project_forge import read_project_forge
from brigade.runs.create_run_directory import create_run_directory
from brigade.runs.decide_run_exit_code import decide_run_exit_code
from brigade.runs.describe_client_switch import describe_client_switch
from brigade.runs.describe_skipped_runs import describe_skipped_runs
from brigade.runs.detach_run import detach_run
from brigade.runs.is_client_on_rate_limit import is_client_on_rate_limit
from brigade.runs.plan_run import RunPlan, RunPlugins, RunRequest, plan_run
from brigade.runs.prune_runs import PruneRequest, prune_runs
from brigade.runs.read_run_setting import RunSettingQuery, read_run_setting
from brigade.runs.run_locations import PROCESSES_FILE
from brigade.runs.run_segments import run_segments
from brigade.runtime import Runtime
from brigade.system.parse_configuration import SLOTS, Configuration
from brigade.system.read_configuration import CONFIGURATION_REQUIRED, read_configuration
from brigade.system.stop_signal_receiver import StopSignalReceiver

DOCUMENT_SCHEMA_VERSION = 1
SINGLE_SEGMENT = 1


def _read_run_request(request) -> RunRequest:
    return RunRequest(
        procedure=request.procedure,
        slot=request.slot,
        project=request.project,
        cwd=request.cwd,
        brief=request.brief,
        arguments=tuple(request.arguments),
        run_id=request.run_id,
        wave=request.wave,
        task=request.task,
        resume=request.resume,
        on_fallback=request.fallback,
    )


def _attach_warnings(document: dict, warnings: list[str]) -> dict:
    if not warnings:
        return document
    return {**document, "warnings": warnings}


def _name_segments(count: int) -> str:
    if count == SINGLE_SEGMENT:
        return f"{count} segment"
    return f"{count} segments"


def _render_text(document: dict) -> str:
    if "outcome" not in document:
        return document["run"]
    return (
        f"run {document['run']}: {document['procedure']} as {document['role']} ({document['slot']})"
        f" {document['outcome']} after {_name_segments(document['segments'])}"
    )


def _read_request(options):
    return argparse.Namespace(**{**vars(options), "arguments": options.extra_arguments})


def _accept_extra_argument(extra: str) -> bool:
    return not extra.startswith("-")


def _decide_exit_code(document: dict) -> int:
    return decide_run_exit_code(document.get("outcome", "done"))


def _describe_diagnostics(document: dict) -> list[str]:
    return document.get("warnings", [])


def _prepare_run(request, configuration: Configuration, runtime: Runtime) -> RunPlan:
    run_request = _read_run_request(request)
    regular = read_run_setting(RunSettingQuery(run_request.project, run_request.slot), configuration, runtime)
    setting = (
        read_run_setting(
            RunSettingQuery(run_request.project, run_request.slot, on_fallback=True), configuration, runtime
        )
        if run_request.on_fallback
        else regular
    )
    forge_slot = ForgeSlot(read_project_forge(setting.project), run_request.slot)
    forge_environment = read_forge_environment(configuration, forge_slot, runtime)
    plugins = RunPlugins(
        client_adapter=runtime.resolve_plugin("client", setting.client),
        document=runtime.resolve_plugin("progress_form", configuration.progress_form),
    )
    plan = plan_run(run_request, setting, plugins, runtime)
    plan = dataclasses.replace(
        plan,
        forge_environment=forge_environment,
        client_switched=describe_client_switch(plan, regular.client, configuration),
    )
    create_run_directory(plan, runtime)
    runtime.trail.locate(plan.run_directory / PROCESSES_FILE)
    return plan


def _return_to_the_client(
    request: argparse.Namespace, configuration: Configuration, runtime: Runtime, plan: RunPlan
) -> RunPlan:
    if not plan.on_fallback:
        return plan
    regular = read_run_setting(RunSettingQuery(request.project, request.slot), configuration, runtime)
    if is_client_on_rate_limit(read_ledger(runtime.paths.state_root).entries, regular.client, runtime.read_clock()):
        return plan
    resumed_on_the_client = argparse.Namespace(
        **{**vars(request), "run_id": plan.run_id, "resume": True, "fallback": False}
    )
    returned = _prepare_run(resumed_on_the_client, configuration, runtime)
    if returned.disposable_worktree != plan.disposable_worktree:
        return plan
    return returned


def run(request: argparse.Namespace, runtime: Runtime) -> dict:
    configuration = read_configuration(runtime, CONFIGURATION_REQUIRED)
    if request.detach:
        plan = _prepare_run(request, configuration, runtime)
        pid = detach_run(plan, runtime)
        return _attach_warnings(
            {"schema_version": DOCUMENT_SCHEMA_VERSION, "run": plan.run_id, "pid": pid}, list(plan.warnings)
        )
    with StopSignalReceiver() as stop:
        plan = _prepare_run(request, configuration, runtime)
        return_to_client = functools.partial(_return_to_the_client, request, configuration, runtime)
        records = run_segments(plan, runtime, stop, return_to_client)
    pruned = prune_runs(PruneRequest(paths=runtime.paths, keep=configuration.runs_kept))
    document = {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "run": plan.run_id,
        "procedure": plan.procedure.name,
        "slot": plan.slot,
        "role": plan.role.role,
        "client": plan.client,
        "project": plan.project,
        "segments": len(records),
        "outcome": records[-1].outcome,
    }
    return _attach_warnings(document, [*plan.warnings, *describe_skipped_runs(pruned.skipped)])


COMMAND = Command(
    path=("run", "start"),
    help="run a procedure as a slot through the client adapter",
    group_help="start a procedure as a slot through the client adapter, list the runs, show one, stop one and prune them",
    arguments=(
        Argument(
            ("procedure",),
            {
                "help": "a procedure name, or the path of its Markdown file; its arguments, key=value words, follow it"
                " before or after the options"
            },
        ),
        Argument(("--slot",), {"required": True, "choices": SLOTS, "help": "the slot the run takes its role from"}),
        Argument(("--project",), {"help": "the registered project the run belongs to"}),
        Argument(("--cwd",), {"help": "the directory the client runs in; the project's path, else the current one"}),
        Argument(("--brief",), {"help": "a file whose text the run receives as its brief"}),
        Argument(("--wave",), {"help": "the name of the wave the run belongs to"}),
        Argument(("--task",), {"help": "the task of the wave the run delivers"}),
        Argument(("--detach",), {"action": "store_true", "help": "run in the background and print the run id"}),
        Argument(("--run-id",), {"help": argparse.SUPPRESS}),
        Argument(("--resume",), {"action": "store_true", "help": argparse.SUPPRESS}),
        Argument(("--fallback",), {"action": "store_true", "help": argparse.SUPPRESS}),
    ),
    run=run,
    read_request=_read_request,
    render_text=_render_text,
    decide_exit_code=_decide_exit_code,
    describe_diagnostics=_describe_diagnostics,
    accept_extra_argument=_accept_extra_argument,
    wake=WAKES_ONCE_RUN,
)
