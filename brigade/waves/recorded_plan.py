from dataclasses import dataclass

from brigade.corpus.read_entities import Entity


@dataclass(frozen=True)
class RecordedPlan:
    project: Entity
    request: str
    milestone: str
