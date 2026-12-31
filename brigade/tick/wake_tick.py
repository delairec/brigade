import dataclasses
from datetime import datetime

from brigade.ledger.append_event import append_event
from brigade.ledger.format_instant import format_instant
from brigade.ledger.tick_woken import TickWoken
from brigade.system.hold_lock import hold_lock
from brigade.system.paths import Paths
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import SLEEP_LOCK_FILE

BY_REF = "ref"
BY_DUE_TIME = "due_time"
BY_CONFIGURATION = "config.toml"
BY_COMMAND = "command"
BY_HAND = "hand"
BY_DAY = "day"
BY_TOOL = "tool"
CAUSES_WITHOUT_A_NEW_COUNT = (BY_DAY, BY_DUE_TIME)


def wake_tick(paths: Paths, instant: datetime, woken: TickWoken) -> bool:
    with hold_lock(paths.lock_directory / SLEEP_LOCK_FILE):
        record = read_sleep_record(paths.sleep_record_file)
        if record.sleep is None:
            return False
        awake = dataclasses.replace(
            record,
            sleep=None,
            ticks_with_nothing_left=0,
            ticks_at_rest=0,
            sleeps_at_next_rest=woken.cause in CAUSES_WITHOUT_A_NEW_COUNT,
            woken_at=format_instant(instant),
        )
        write_json_atomically(paths.sleep_record_file, awake.to_document())
        append_event(paths, instant, woken)
    return True
