import dataclasses
import shlex
from pathlib import Path

from brigade.corpus.read_entities import Entity
from brigade.recipes.locate_recipes import locate_recipes
from brigade.recipes.read_project_commands import read_project_commands
from brigade.runtime import Runtime
from brigade.system.list_linked_tools import list_linked_tools
from brigade.system.registered_tool import RegisteredTool
from brigade.system.run_process import EVERY_EXIT_CODE, ProcessRequest
from brigade.tasks.run_project_checks import run_project_checks
from brigade.tick.commit_checks import CommandResult, CommitChecks
from brigade.tick.write_commit_checks import write_commit_checks

SETUP_RECIPE = "setup"
SETUP_TIMEOUT_S = 1800.0


def _run_setup_step(runtime: Runtime, worktree: Path, argv: tuple[str, ...]) -> CommandResult:
    record = runtime.run_process(
        ProcessRequest(
            argv=argv,
            cwd=str(worktree),
            timeout_s=SETUP_TIMEOUT_S,
            acceptable_exit_codes=EVERY_EXIT_CODE,
        )
    )
    return CommandResult(command=shlex.join(argv), exit_code=record.exit_code)


def _keep_found_throughout(before: tuple[RegisteredTool, ...], after: tuple[RegisteredTool, ...]) -> tuple:
    return tuple(dataclasses.replace(tool, found=tool.found and tool in after) for tool in before)


def run_commit_checks(runtime: Runtime, project: Entity, worktree: Path, commit: str) -> CommitChecks:
    tools_before = list_linked_tools(runtime.paths)
    setup = read_project_commands(locate_recipes(worktree, project, runtime.paths), SETUP_RECIPE, runtime.run_process)
    results = (
        *(_run_setup_step(runtime, worktree, argv) for argv in setup),
        *(
            CommandResult(command=check.command, exit_code=check.record.exit_code)
            for check in run_project_checks(runtime, project, worktree)
        ),
    )
    tools = _keep_found_throughout(tools_before, list_linked_tools(runtime.paths))
    checks = CommitChecks(project=project.name, commit=commit, results=results, tools=tools)
    write_commit_checks(runtime.paths.state_root, checks)
    return checks
