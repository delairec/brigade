import tomllib
from importlib.resources.abc import Traversable

from brigade.errors import BrigadeError
from brigade.recipes.recipe_found import RecipeFound

RECIPE_SUFFIX = ".toml"


def _read_document(entry: Traversable) -> dict:
    try:
        return tomllib.loads(entry.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise BrigadeError(f"{entry}: is not TOML: {error}") from None
    except OSError as error:
        raise BrigadeError(f"{entry}: cannot be read: {error.strerror}") from None


def read_recipe_files(directory: Traversable, source: str) -> list[RecipeFound]:
    if not directory.is_dir():
        return []
    return [
        RecipeFound(
            name=entry.name.removesuffix(RECIPE_SUFFIX),
            source=source,
            document=_read_document(entry),
        )
        for entry in sorted(directory.iterdir(), key=lambda entry: entry.name)
        if entry.name.endswith(RECIPE_SUFFIX)
    ]
