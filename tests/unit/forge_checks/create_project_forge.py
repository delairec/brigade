from brigade.corpus.read_entities import Entity, EntityField
from brigade.forge_checks.project_forge import ProjectForge


def create_project_forge(forge: object, *fields: EntityField) -> ProjectForge:
    project = Entity(
        name="oak",
        fields=(EntityField(name="PATH", value="/srv/oak"), EntityField(name="MAIN", value="main"), *fields),
    )
    return ProjectForge(project=project, forge=forge, forge_name="github", environment={"GH_TOKEN": "token-of-octo"})
