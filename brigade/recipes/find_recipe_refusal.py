from brigade.recipes.lint_recipe import RecipeResolvers, lint_recipe

FINDING_SEPARATOR = "; "


def find_recipe_refusal(document: dict, resolvers: RecipeResolvers) -> str | None:
    return FINDING_SEPARATOR.join(lint_recipe(document, resolvers)) or None
