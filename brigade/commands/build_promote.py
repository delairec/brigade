import argparse
from pathlib import Path

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.commands._read_attribution import read_attribution
from brigade.commands._read_forge_environment import BUILD_SLOT, ForgeSlot, read_forge_environment
from brigade.registry.read_project_forge import read_project_forge
from brigade.runtime import Runtime
from brigade.system.read_configuration import CONFIGURATION_REQUIRED, read_configuration
from brigade.tasks.locate_task_worktree import locate_task_worktree
from brigade.tasks.promote_task import TaskPromotionDemand, promote_task


def _render_text(document: dict) -> str:
    return f"@TASK.{document['task']} implemented, delivered by #{document['pr']}, in {document['commit']}"


def build_promote(request: argparse.Namespace, runtime: Runtime) -> dict:
    configuration = read_configuration(runtime, CONFIGURATION_REQUIRED)
    located = locate_task_worktree(runtime, Path.cwd(), request.task)
    forge_slot = ForgeSlot(read_project_forge(located.project), BUILD_SLOT)
    return promote_task(
        runtime,
        TaskPromotionDemand(
            path=Path.cwd(),
            task=request.task,
            pr=request.pr,
            environment=read_forge_environment(configuration, forge_slot, runtime),
            attribution=tuple(read_attribution(configuration, runtime)),
        ),
    )


COMMAND = Command(
    path=("build", "promote"),
    help="set a task implemented and delivered by its pull request, then commit and push the promotion",
    arguments=(
        Argument(("task",), {"nargs": "?"}),
        Argument(("--pr",), {"type": int, "help": "the pull request that delivers the task, when not the last opened"}),
    ),
    run=build_promote,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
