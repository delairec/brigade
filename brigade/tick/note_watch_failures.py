import dataclasses

from brigade.ledger.append_event import append_event
from brigade.ledger.format_instant import format_instant
from brigade.ledger.tick_watch_failed import TickWatchFailed
from brigade.runtime import Runtime
from brigade.tick.sleep_record import SleepRecord, WatchFailure
from brigade.tick.update_sleep_record import update_sleep_record


def note_watch_failures(runtime: Runtime, failures: dict[str, str]) -> None:
    def note(record: SleepRecord) -> SleepRecord:
        known = record.watch_failures
        for project, error in failures.items():
            if project not in known:
                append_event(runtime.paths, runtime.now, TickWatchFailed(project=project, error=error))
        since = format_instant(runtime.now)
        noted = {project: known.get(project, WatchFailure(error, since)) for project, error in failures.items()}
        return dataclasses.replace(record, watch_failures=noted)

    update_sleep_record(runtime.paths, note)
