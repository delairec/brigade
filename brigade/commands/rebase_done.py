import argparse
from pathlib import Path

from brigade.command import WAKES_ONCE_RUN, Argument, Command
from brigade.errors import BrigadeError
from brigade.git.check_ancestor import check_ancestor
from brigade.git.fetch_branches import BranchesFetch, fetch_branches
from brigade.git.locate_main_checkout import locate_main_checkout
from brigade.git.locate_worktree_root import locate_worktree_root
from brigade.git.push_branch import REMOTE
from brigade.git.read_head import read_head
from brigade.registry.read_projects import read_projects
from brigade.registry.require_project_at import require_project_at
from brigade.runtime import Runtime
from brigade.tasks.find_task_base import find_task_base
from brigade.verify.find_opened_task import find_opened_task

DOCUMENT_SCHEMA_VERSION = 1
ENVIRONMENT_OF_THE_RUN = {}
NOT_AN_ANCESTOR = 1


def _render_text(document: dict) -> str:
    return (
        f"{document['branch']} at {document['head']} descends from {document['base']}"
        f" for #{document['pr']}, @TASK.{document['task']}; push it with brigade build push"
    )


def rebase_done(request: argparse.Namespace, runtime: Runtime) -> dict:
    run_process = runtime.run_process
    worktree = locate_worktree_root(run_process, Path.cwd())
    project = require_project_at(read_projects(runtime), locate_main_checkout(run_process, worktree))
    found = find_opened_task(runtime, project.name, request.pr)
    branch, base = found.opened.branch, find_task_base(runtime, worktree, project, found.opened.task)
    fetch_branches(
        run_process, BranchesFetch(repository=worktree, branches=(base, branch), environment=ENVIRONMENT_OF_THE_RUN)
    )
    if check_ancestor(run_process, worktree, f"{REMOTE}/{base}", "HEAD").exit_code == NOT_AN_ANCESTOR:
        raise BrigadeError(f"{branch} does not descend from the head of {base}: rebase it first")
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "project": project.name,
        "pr": request.pr,
        "task": found.opened.task,
        "branch": branch,
        "base": base,
        "head": read_head(run_process, worktree),
    }


COMMAND = Command(
    path=("rebase", "done"),
    help="check that the branch of the pull request of a task descends from the head of its base, pushing nothing",
    group_help="put the pull request of a task back on its base",
    arguments=(Argument(("pr",), {"type": int, "help": "the number of the pull request"}),),
    run=rebase_done,
    render_text=_render_text,
    wake=WAKES_ONCE_RUN,
)
