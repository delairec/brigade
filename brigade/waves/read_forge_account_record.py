import json
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.validate_document import DocumentInvalid, validate_document
from brigade.waves.forge_account_record import FORGE_ACCOUNT_RECORD_SHAPE, ForgeAccountRecord


def read_forge_account_record(path: Path) -> ForgeAccountRecord:
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ForgeAccountRecord()
    try:
        document = json.loads(content)
    except ValueError:
        raise BrigadeError(f"{path} is not a forge account record: not a JSON document") from None
    try:
        validate_document(document, FORGE_ACCOUNT_RECORD_SHAPE)
    except DocumentInvalid as problem:
        raise BrigadeError(f"{path} is not a forge account record: {problem}") from None
    return ForgeAccountRecord.from_document(document)
