import dataclasses
from datetime import datetime

from brigade.ledger.tick_woken import TickWoken
from brigade.system.paths import Paths
from brigade.tick.update_sleep_record import update_sleep_record
from brigade.tick.wake_tick import BY_COMMAND, wake_tick


def note_changing_command(paths: Paths, instant: datetime, command: str) -> None:
    if not paths.sleep_record_file.exists():
        return
    if not wake_tick(paths, instant, TickWoken(cause=BY_COMMAND, detail=f"brigade {command}")):
        update_sleep_record(paths, lambda record: dataclasses.replace(record, commands_run=record.commands_run + 1))
