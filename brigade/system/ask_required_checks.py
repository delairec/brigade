from dataclasses import dataclass

from brigade.errors import BrigadeError
from brigade.runtime import Runtime
from brigade.system.forge_shapes import FORGE_ANSWER_SHAPES
from brigade.system.validate_document import DocumentInvalid, validate_document

OPERATION = "list_required_checks"
DOCUMENT_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class RequiredChecksQuery:
    repository: str
    branch: str
    environment: dict


def ask_required_checks(
    forge: object, forge_name: str, query: RequiredChecksQuery, runtime: Runtime
) -> tuple[str, ...]:
    if not hasattr(forge, OPERATION):
        return ()
    answer = forge.list_required_checks(
        {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "repository": query.repository,
            "branch": query.branch,
            "environment": query.environment,
        },
        runtime,
    )
    try:
        validate_document(answer, FORGE_ANSWER_SHAPES[OPERATION])
    except DocumentInvalid as problem:
        raise BrigadeError(f"forge plugin {forge_name} answered {OPERATION}: {problem}") from None
    return tuple(answer["checks"])
