import dataclasses
from collections.abc import Callable
from datetime import datetime, timedelta

from brigade.corpus.read_entities import Entity
from brigade.ledger.format_instant import format_instant
from brigade.ledger.tick_woken import TickWoken
from brigade.runtime import Runtime
from brigade.tick.digest_configuration import digest_configuration
from brigade.tick.find_moved_ref import find_moved_ref
from brigade.tick.list_active_projects import list_active_projects
from brigade.tick.list_due_runs import list_due_runs
from brigade.tick.note_watch_failures import note_watch_failures
from brigade.tick.read_heads_of_projects import read_heads_of_projects
from brigade.tick.sleep_record import SleepRecord
from brigade.tick.update_sleep_record import update_sleep_record
from brigade.tick.wake_tick import BY_CONFIGURATION, BY_DAY, BY_DUE_TIME, BY_REF, wake_tick

LONGEST_SLEEP = timedelta(hours=24)
NOTHING_DUE = None


def _find_due(runtime: Runtime, record: SleepRecord) -> str | None:
    passed = [due.what for due in record.due_instants if datetime.fromisoformat(due.at) <= runtime.now]
    entries = runtime.read_ledger(runtime.paths.state_root).entries
    return next(iter((*passed, *list_due_runs(runtime, entries))), NOTHING_DUE)


def _find_cause_on_the_machine(runtime: Runtime, record: SleepRecord) -> TickWoken | None:
    if runtime.now - datetime.fromisoformat(record.last_full_tick) >= LONGEST_SLEEP:
        return TickWoken(cause=BY_DAY, detail=None)
    if digest_configuration(runtime.paths) != record.configuration_digest:
        return TickWoken(cause=BY_CONFIGURATION, detail=None)
    due = _find_due(runtime, record)
    return None if due is None else TickWoken(cause=BY_DUE_TIME, detail=due)


def _find_cause_in_the_refs(
    runtime: Runtime, record: SleepRecord, equip_environment: Callable[[], Callable[[Entity, str], dict]]
) -> TickWoken | None:
    read_environment = equip_environment()
    reading = read_heads_of_projects(runtime, list_active_projects(runtime), read_environment)
    note_watch_failures(runtime, reading.failures)
    moved = find_moved_ref(record.refs, reading.heads)
    return None if moved is None else TickWoken(cause=BY_REF, detail=moved)


def watch_for_work(
    runtime: Runtime,
    record: SleepRecord,
    equip_environment: Callable[[], Callable[[Entity, str], dict]],
) -> bool:
    cause = _find_cause_on_the_machine(runtime, record) or _find_cause_in_the_refs(runtime, record, equip_environment)
    if cause is not None:
        wake_tick(runtime.paths, runtime.now, cause)
        return True
    watched = format_instant(runtime.now)
    update_sleep_record(runtime.paths, lambda kept: dataclasses.replace(kept, last_watch=watched))
    return False
