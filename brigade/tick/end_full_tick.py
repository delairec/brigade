import dataclasses
from dataclasses import dataclass

from brigade.ledger.append_event import append_event
from brigade.ledger.format_instant import format_instant
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.tick_slept import TickSlept
from brigade.runtime import Runtime
from brigade.tick.build_snapshot import Snapshot
from brigade.tick.count_rest import count_rest
from brigade.tick.holds_new_fact import holds_new_fact
from brigade.tick.holds_unread_work import holds_unread_work
from brigade.tick.judge_rest import RestReading, judge_rest
from brigade.tick.last_cycle import LastCycle
from brigade.tick.list_due_instants import list_due_instants
from brigade.tick.list_followed_branches import list_followed_branches
from brigade.tick.open_full_tick import TickOpening
from brigade.tick.sleep_record import Sleep, SleepRecord
from brigade.tick.start_full_tick import TickStart
from brigade.tick.update_sleep_record import update_sleep_record


@dataclass(frozen=True)
class TickEnding:
    opening: TickOpening
    last_cycle: LastCycle
    disturbed: bool


def _list_refs(start: TickStart, snapshot: Snapshot) -> dict[str, dict[str, str | None]]:
    return {
        project: {
            branch: start.heads.get(project, {}).get(branch)
            for branch in (main, *list_followed_branches(snapshot, project))
        }
        for project, main in start.mains.items()
    }


def _record_sleep(runtime: Runtime, sleep: Sleep) -> None:
    awaits = tuple(awaited.act for awaited in sleep.awaits)
    append_event(runtime.paths, runtime.now, TickSlept(count=sleep.count, reason=sleep.reason, awaits=awaits))


def _is_disturbed(entries: tuple[LedgerEntry, ...], start: TickStart, ending: TickEnding) -> bool:
    return (
        ending.disturbed
        or holds_new_fact(entries, ending.opening.known_entries)
        or holds_unread_work(entries, frozenset(start.mains), ending.last_cycle.snapshot)
    )


def end_full_tick(runtime: Runtime, start: TickStart, ending: TickEnding) -> None:
    entries = runtime.read_ledger(runtime.paths.state_root).entries
    snapshot = ending.last_cycle.snapshot
    disturbed = _is_disturbed(entries, start, ending)
    signalled = frozenset(entry.event.fingerprint for entry in entries if isinstance(entry.event, InboxRecorded))

    def end(record: SleepRecord) -> SleepRecord:
        rest = judge_rest(
            RestReading(
                last_cycle=ending.last_cycle,
                previous_holds=frozenset(record.holds),
                disturbed=disturbed or record.commands_run != ending.opening.commands_run,
            )
        )
        counted = count_rest(record, rest, runtime.now)
        if counted.sleep is not None:
            _record_sleep(runtime, counted.sleep)
        return dataclasses.replace(
            counted,
            woken_at=None,
            last_full_tick=format_instant(runtime.now),
            configuration_digest=ending.opening.configuration_digest,
            refs=_list_refs(start, snapshot),
            due_instants=list_due_instants(snapshot, signalled, ending.last_cycle.on_hold),
            holds=rest.holds,
        )

    update_sleep_record(runtime.paths, end)
