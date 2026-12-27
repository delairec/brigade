from dataclasses import dataclass
from pathlib import Path

from brigade.commands._locate_checkout import locate_checkout
from brigade.corpus.read_entities import Entity
from brigade.orders.convert_order import Order
from brigade.registry.find_project import find_project
from brigade.registry.read_project_field import read_project_field
from brigade.registry.read_projects import read_projects
from brigade.runtime import Runtime

NO_PROJECT = None


@dataclass(frozen=True)
class OrderProject:
    entity: Entity | None
    path: Path


def locate_order_project(runtime: Runtime, order: Order) -> OrderProject:
    if order.project is None:
        return OrderProject(entity=NO_PROJECT, path=locate_checkout(runtime))
    entity = find_project(read_projects(runtime), order.project)
    return OrderProject(entity=entity, path=Path(read_project_field(entity, "PATH")))
