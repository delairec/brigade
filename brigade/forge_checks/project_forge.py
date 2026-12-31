from dataclasses import dataclass

from brigade.corpus.read_entities import Entity


@dataclass(frozen=True)
class ProjectForge:
    project: Entity
    forge: object
    forge_name: str
    environment: dict
