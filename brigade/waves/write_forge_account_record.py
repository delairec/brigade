from pathlib import Path

from brigade.system.write_json_atomically import write_json_atomically
from brigade.waves.forge_account_record import ForgeAccountRecord


def write_forge_account_record(path: Path, record: ForgeAccountRecord) -> None:
    write_json_atomically(path, record.to_document())
