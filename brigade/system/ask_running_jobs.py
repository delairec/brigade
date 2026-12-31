from dataclasses import dataclass

from brigade.errors import BrigadeError
from brigade.runtime import Runtime
from brigade.system.forge_shapes import FORGE_ANSWER_SHAPES
from brigade.system.validate_document import DocumentInvalid, validate_document

OPERATION = "read_running_jobs"
DOCUMENT_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class RunningJobsQuery:
    repository: str
    commit: str
    environment: dict


def ask_running_jobs(forge: object, forge_name: str, query: RunningJobsQuery, runtime: Runtime) -> bool:
    answer = forge.read_running_jobs(
        {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "repository": query.repository,
            "commit": query.commit,
            "environment": query.environment,
        },
        runtime,
    )
    try:
        validate_document(answer, FORGE_ANSWER_SHAPES[OPERATION])
    except DocumentInvalid as problem:
        raise BrigadeError(f"forge plugin {forge_name} answered {OPERATION}: {problem}") from None
    return answer["running"]
