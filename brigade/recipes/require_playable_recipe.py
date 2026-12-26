from brigade.errors import BrigadeError
from brigade.recipes.lint_recipe import find_schema_refusal


def require_playable_recipe(name: str, document: dict) -> None:
    refusal = find_schema_refusal(document)
    if refusal is not None:
        raise BrigadeError(f"brigade recipe lint refuses the recipe {name}: {refusal}")
