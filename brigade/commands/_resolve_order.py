from dataclasses import dataclass
from pathlib import Path

from brigade.commands._locate_order_project import locate_order_project
from brigade.commands._locate_recipe_places import locate_recipe_places
from brigade.corpus.read_entities import Entity
from brigade.orders.convert_order import Order
from brigade.recipes.resolve_recipe import resolve_recipe
from brigade.runtime import Runtime


@dataclass(frozen=True)
class ResolvedOrder:
    order: Order
    project_entity: Entity | None
    project: Path
    recipe: dict


def resolve_order(runtime: Runtime, order: Order) -> ResolvedOrder:
    project = locate_order_project(runtime, order)
    recipe = resolve_recipe(order.recipe, locate_recipe_places(project.path, runtime), runtime.run_process).document
    return ResolvedOrder(order=order, project_entity=project.entity, project=project.path, recipe=recipe)
