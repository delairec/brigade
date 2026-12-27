import argparse

from brigade.command import Argument, Command
from brigade.commands._equip_recipe_resolvers import equip_recipe_resolvers
from brigade.commands._locate_checkout import locate_checkout
from brigade.commands._locate_recipe_places import locate_recipe_places
from brigade.recipes.lint_recipe import lint_recipe
from brigade.recipes.resolve_recipe import resolve_recipe
from brigade.runtime import Runtime
from brigade.system.check_shapes import FAILED, OK

DOCUMENT_SCHEMA_VERSION = 1


def _render_text(document: dict) -> str:
    lines = [f"{document['result']}  recipe {document['recipe']} ({document['source']})"]
    lines.extend(f"  {finding}" for finding in document["findings"])
    return "\n".join(lines)


def _decide_exit_code(document: dict) -> int:
    return int(document["result"] == FAILED)


def recipe_lint(request: argparse.Namespace, runtime: Runtime) -> dict:
    project = locate_checkout(runtime)
    recipe = resolve_recipe(request.name, locate_recipe_places(project, runtime), runtime.run_process)
    findings = lint_recipe(recipe.document, equip_recipe_resolvers(project, runtime))
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "recipe": request.name,
        "source": recipe.source,
        "result": FAILED if findings else OK,
        "findings": findings,
    }


COMMAND = Command(
    path=("recipe", "lint"),
    help="check the recipe named against the schema, its names and its params; exits 1 on a finding",
    arguments=(Argument(("name",), {"help": "the name of the recipe"}),),
    run=recipe_lint,
    render_text=_render_text,
    decide_exit_code=_decide_exit_code,
)
