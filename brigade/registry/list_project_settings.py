from brigade.corpus.read_entities import Entity, EntityField

DISCOVERED_FIELDS = ("PATH", "REMOTE", "MAIN", "CORPUS", "MODE", "FORGE")
STATUS_FIELD = "STATUS"


def list_project_settings(project: Entity) -> tuple[EntityField, ...]:
    return tuple(field for field in project.fields if field.name not in (*DISCOVERED_FIELDS, STATUS_FIELD))
