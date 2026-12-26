from brigade.errors import BrigadeError
from brigade.recipes.find_recipe_refusal import find_recipe_refusal
from brigade.recipes.lint_recipe import RecipeResolvers


def require_playable_recipe(name: str, document: dict, resolvers: RecipeResolvers) -> None:
    refusal = find_recipe_refusal(document, resolvers)
    if refusal is not None:
        raise BrigadeError(f"brigade recipe lint refuses the recipe {name}: {refusal}")
