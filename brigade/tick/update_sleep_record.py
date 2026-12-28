from collections.abc import Callable

from brigade.system.hold_lock import hold_lock
from brigade.system.paths import Paths
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import SLEEP_LOCK_FILE, SleepRecord


def update_sleep_record(paths: Paths, change: Callable[[SleepRecord], SleepRecord]) -> SleepRecord:
    with hold_lock(paths.lock_directory / SLEEP_LOCK_FILE):
        updated = change(read_sleep_record(paths.sleep_record_file))
        write_json_atomically(paths.sleep_record_file, updated.to_document())
    return updated
