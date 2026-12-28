from brigade.corpus.read_entities import Entity
from brigade.registry.read_project_field import read_project_field
from brigade.registry.read_projects import read_projects
from brigade.runtime import Runtime

STATUS_FIELD = "STATUS"
PAUSED_STATUS = "paused"


def list_active_projects(runtime: Runtime) -> tuple[Entity, ...]:
    if not runtime.paths.schema_file.exists():
        return ()
    return tuple(
        project for project in read_projects(runtime) if read_project_field(project, STATUS_FIELD) != PAUSED_STATUS
    )
