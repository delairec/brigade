from collections.abc import Callable
from dataclasses import dataclass

from brigade.corpus.read_entities import Entity
from brigade.registry.read_project_field import read_project_field
from brigade.runtime import Runtime
from brigade.tick.list_active_projects import list_active_projects
from brigade.tick.note_watch_failures import note_watch_failures
from brigade.tick.read_heads_of_projects import read_heads_of_projects

MAIN_FIELD = "MAIN"


@dataclass(frozen=True)
class ForgeAccess:
    read_environment: Callable[[Entity, str], dict]
    silenced_projects: frozenset[str] = frozenset()


@dataclass(frozen=True)
class TickStart:
    mains: dict[str, str]
    heads: dict[str, dict[str, str]]


def start_full_tick(runtime: Runtime, access: ForgeAccess) -> TickStart:
    projects = list_active_projects(runtime)
    answering = tuple(project for project in projects if project.name not in access.silenced_projects)
    reading = read_heads_of_projects(runtime, answering, access.read_environment)
    note_watch_failures(runtime, reading.failures)
    return TickStart(
        mains={project.name: read_project_field(project, MAIN_FIELD) for project in projects},
        heads=reading.heads,
    )
