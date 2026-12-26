from dataclasses import dataclass
from pathlib import Path

from brigade.commands._locate_checkout import locate_checkout
from brigade.commands._locate_recipe_places import locate_recipe_places
from brigade.corpus.read_entities import Entity
from brigade.orders.convert_order import Order
from brigade.recipes.resolve_recipe import resolve_recipe
from brigade.registry.find_project import find_project
from brigade.registry.read_project_field import read_project_field
from brigade.registry.read_projects import read_projects
from brigade.runtime import Runtime

NO_PROJECT = None


@dataclass(frozen=True)
class ResolvedOrder:
    order: Order
    project_entity: Entity | None
    project: Path
    recipe: dict


def _find_order_project(order: Order, runtime: Runtime) -> Entity | None:
    if order.project is None:
        return NO_PROJECT
    return find_project(read_projects(runtime), order.project)


def _locate_project(project: Entity | None, runtime: Runtime) -> Path:
    if project is None:
        return locate_checkout(runtime)
    return Path(read_project_field(project, "PATH"))


def resolve_order(runtime: Runtime, order: Order) -> ResolvedOrder:
    project_entity = _find_order_project(order, runtime)
    project = _locate_project(project_entity, runtime)
    recipe = resolve_recipe(order.recipe, locate_recipe_places(project, runtime), runtime.run_process).document
    return ResolvedOrder(order=order, project_entity=project_entity, project=project, recipe=recipe)
