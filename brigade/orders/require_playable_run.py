from brigade.errors import BrigadeError
from brigade.orders.convert_order import Order
from brigade.orders.read_order_run import read_order_run
from brigade.recipes.find_recipe_refusal import find_recipe_refusal
from brigade.recipes.lint_recipe import RecipeResolvers
from brigade.runtime import Runtime


def require_playable_run(runtime: Runtime, order: Order, run_id: str, resolvers: RecipeResolvers) -> None:
    refusal = find_recipe_refusal(read_order_run(runtime, run_id).recipe, resolvers)
    if refusal is not None:
        raise BrigadeError(
            f"brigade recipe lint refuses the recipe {order.recipe}, as run {run_id} of @ORDER.{order.name} holds it:"
            f" {refusal}; run brigade order cancel {order.name}, then brigade order new {order.recipe}"
        )
