import re
from dataclasses import dataclass

from brigade.corpus.locate_entity_block import locate_entity_block
from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import BrigadeError
from brigade.registry.change_registry import REGISTRY_FILE
from brigade.registry.list_project_settings import DISCOVERED_FIELDS
from brigade.registry.render_project_entity import render_project_entity

ENTITY_TYPE = "PROJECT"
WRITTEN_FIELD = re.compile(r"(?:^\t//.*\n)*^\t[A-Z].*\n(?:^\t\t.*\n)*", re.MULTILINE)


@dataclass(frozen=True)
class ProjectRewrite:
    registered: Entity
    discovered: Entity
    removed: tuple[EntityField, ...]


@dataclass(frozen=True)
class RewrittenProject:
    text: str
    project: Entity


def _select_kept(rewrite: ProjectRewrite, written: list[str]) -> list[tuple[EntityField, str]]:
    removed = list(rewrite.removed)
    kept = []
    for field, field_text in zip(rewrite.registered.fields, written, strict=True):
        if field in removed:
            removed.remove(field)
        elif field.name not in DISCOVERED_FIELDS:
            kept.append((field, field_text))
    return kept


def rewrite_project_entity(text: str, rewrite: ProjectRewrite) -> RewrittenProject:
    lines = [f"{line}\n" for line in text.splitlines()]
    block = locate_entity_block(lines, ENTITY_TYPE, rewrite.registered.name)
    if block is None:
        raise BrigadeError(f"@PROJECT.{rewrite.registered.name} is not written in {REGISTRY_FILE}")
    kept = _select_kept(rewrite, WRITTEN_FIELD.findall("".join(lines[block.start : block.stop])))
    entity_text = render_project_entity(rewrite.discovered) + "".join(field_text for _, field_text in kept)
    following = "".join(lines[block.stop :])
    separator = "\n" if following else ""
    return RewrittenProject(
        text="".join(lines[: block.start]) + entity_text + separator + following,
        project=Entity(
            name=rewrite.discovered.name, fields=(*rewrite.discovered.fields, *(field for field, _ in kept))
        ),
    )
