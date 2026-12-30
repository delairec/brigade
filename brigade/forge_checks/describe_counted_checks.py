from brigade.corpus.read_entities import Entity
from brigade.forge_checks.read_check_rules import COUNT_ALL_FIELD, COUNTED_AS_OPTIONAL
from brigade.registry.read_project_field import read_project_field


def describe_counted_checks(project: Entity) -> str:
    main = read_project_field(project, "MAIN")
    return (
        f"{project.name}: {main} requires no check on the forge, so every check run counts; set the required checks"
        f" of {main} on the forge, or {COUNT_ALL_FIELD} {COUNTED_AS_OPTIONAL} on @PROJECT.{project.name}"
    )
