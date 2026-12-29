from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from brigade.corpus.read_entities import Entity
from brigade.errors import BrigadeError
from brigade.git.fetch_branches import REMOTE
from brigade.git.read_branch_commits import RemoteReading
from brigade.registry.is_on_a_forge import is_on_a_forge
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.system.parse_configuration import CLI_KEY

THE_CLONE_ITSELF = "."


@dataclass(frozen=True)
class HeadsReading:
    heads: dict[str, dict[str, str]] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)


def read_heads_of_projects(
    runtime: Runtime, projects: tuple[Entity, ...], read_environment: Callable[[Entity, str], dict]
) -> HeadsReading:
    heads = {}
    failures = {}
    for project in projects:
        try:
            heads[project.name] = runtime.read_branch_commits(
                runtime.run_process,
                RemoteReading(
                    repository=Path(read_project_field(project, "PATH")),
                    remote=REMOTE if is_on_a_forge(project) else THE_CLONE_ITSELF,
                    environment=read_environment(project, CLI_KEY),
                ),
            )
        except BrigadeError as error:
            failures[project.name] = str(error)
    return HeadsReading(heads=heads, failures=failures)
