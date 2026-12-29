import argparse
from datetime import datetime, timedelta

from brigade.command import Command
from brigade.commands._find_installed_scheduler import find_installed_scheduler
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.read_ledger import read_ledger
from brigade.runtime import Runtime
from brigade.system.read_configuration import CONFIGURATION_OPTIONAL, read_configuration
from brigade.system.scheduler_state import SchedulerState
from brigade.tick.describe_heartbeat import describe_heartbeat
from brigade.tick.describe_sleep import describe_sleep
from brigade.tick.heartbeat import Heartbeat
from brigade.tick.read_heartbeat import read_heartbeat
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.render_sleep_lines import render_sleep_lines
from brigade.tick.sleep_record import SleepRecord
from brigade.waves.read_task_state import PARKED_STATE, TASK_EVENTS, read_task_state
from brigade.waves.read_wave_pause import read_wave_pause
from brigade.waves.summarize_waves import summarize_waves

DOCUMENT_SCHEMA_VERSION = 1
STALE_EXIT_CODE = 1
NEVER_FIRED = None


def _find_last_firing(heartbeat: Heartbeat | None, record: SleepRecord) -> datetime | None:
    firings = [firing for firing in (getattr(heartbeat, "ts", None), record.last_watch) if firing is not None]
    return max(map(datetime.fromisoformat, firings), default=NEVER_FIRED)


def _is_stale(last_firing: datetime | None, status: SchedulerState, now: datetime, minutes: int) -> bool:
    if last_firing is None:
        return status.installed
    return now - last_firing > timedelta(minutes=minutes)


def _list_open_waves(entries: tuple[LedgerEntry, ...]) -> list[str]:
    return [summary.started.wave for summary in summarize_waves(entries) if summary.is_open]


def _list_halted_waves(events: tuple, waves: list[str]) -> list[dict]:
    halts = [(wave, read_wave_pause(events, wave)) for wave in waves]
    return [{"wave": wave, **halt.to_document()} for wave, halt in halts if halt is not None]


def _list_parked_tasks(events: tuple, waves: list[str]) -> list[dict]:
    last_events = {
        (event.wave, event.task): event for event in events if isinstance(event, TASK_EVENTS) and event.wave in waves
    }
    return [
        {"task": task, "wave": wave, "reason": event.reason}
        for (wave, task), event in last_events.items()
        if read_task_state(event) == PARKED_STATE
    ]


def _render_last_tick(last_tick) -> str:
    if last_tick is None:
        return "never"
    return f"{last_tick['ts']}, {last_tick['actions_applied']} actions applied in {last_tick['duration_ms']} ms"


def _render_staleness(document: dict) -> str:
    if document["last_tick"] is None:
        return "no tick ran while a scheduler is installed"
    return f"the last tick is older than {document['tick_stale_after']} minutes"


def _render_halted_wave(halt: dict) -> str:
    if halt["resume_at"] is None:
        return f"parked     {halt['wave']}, {halt['reason']}, resumes on brigade wave resume"
    return f"blocked    {halt['wave']}, {halt['reason']}, resumes at {halt['resume_at']}"


def _render_parked_task(task: dict) -> str:
    if task["reason"] is None:
        return f"parked     {task['task']} of {task['wave']}"
    return f"parked     {task['task']} of {task['wave']}, {task['reason']}"


def _render_text(document: dict) -> str:
    lines = [f"scheduler  {document['scheduler']}", *(f"unit       {unit}" for unit in document["unit_files"])]
    if document["cron_line"] is not None:
        lines.append(f"cron line  {document['cron_line']}")
    if document["next_activation"] is not None:
        lines.append(f"next       {document['next_activation']}")
    lines.append(f"last tick  {_render_last_tick(document['last_tick'])}")
    lines.extend(render_sleep_lines(document["sleep"]))
    if document["stale"]:
        lines.append(f"stale      {_render_staleness(document)}")
    lines.extend(_render_halted_wave(halt) for halt in document["halted_waves"])
    lines.extend(_render_parked_task(task) for task in document["parked_tasks"])
    return "\n".join(lines)


def _decide_exit_code(document: dict) -> int:
    return STALE_EXIT_CODE if document["stale"] else 0


def scheduler_status(request: argparse.Namespace, runtime: Runtime) -> dict:
    name, status = find_installed_scheduler(runtime)
    minutes = read_configuration(runtime, CONFIGURATION_OPTIONAL).tick_stale_after
    heartbeat = read_heartbeat(runtime.paths.heartbeat_file)
    record = read_sleep_record(runtime.paths.sleep_record_file)
    entries = read_ledger(runtime.paths.state_root).entries
    events = tuple(entry.event for entry in entries)
    open_waves = _list_open_waves(entries)
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "scheduler": name,
        "unit_files": list(status.unit_files),
        "cron_line": status.cron_line,
        "next_activation": status.next_activation,
        "last_tick": describe_heartbeat(heartbeat),
        "tick_stale_after": minutes,
        "stale": _is_stale(_find_last_firing(heartbeat, record), status, runtime.now, minutes),
        "sleep": describe_sleep(record),
        "halted_waves": _list_halted_waves(events, open_waves),
        "parked_tasks": _list_parked_tasks(events, open_waves),
    }


COMMAND = Command(
    path=("scheduler", "status"),
    help="report the scheduler installed, whether its tick is asleep or stale, the parked and blocked waves and the parked tasks",
    group_help="install what fires the tick, report it, and wake it",
    run=scheduler_status,
    render_text=_render_text,
    decide_exit_code=_decide_exit_code,
)
