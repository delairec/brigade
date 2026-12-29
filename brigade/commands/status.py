import argparse
from collections import Counter
from datetime import datetime

from brigade.command import Command
from brigade.corpus.read_entities import Entity, read_entities
from brigade.inbox.read_inbox import NEW_STATUS, Signal, read_inbox
from brigade.inbox.render_age import render_age
from brigade.ledger.describe_last_milestone_reported import describe_last_milestone_reported
from brigade.ledger.format_duration import format_duration
from brigade.ledger.format_instant import format_instant
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_pr_opened import MilestonePrOpened
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.read_ledger import read_ledger
from brigade.ledger.sum_quota_usage import sum_quota_usage
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_parked import WaveParked
from brigade.orders.convert_order import convert_order
from brigade.orders.describe_parking import describe_parking
from brigade.orders.read_order_facts import ORDER_EVENTS
from brigade.registry.read_project_field import read_project_field
from brigade.registry.read_project_forge import read_project_forge
from brigade.registry.read_projects import read_projects
from brigade.registry.require_operational_corpus import require_operational_corpus
from brigade.runs.list_runs import list_runs
from brigade.runtime import Runtime
from brigade.studies.describe_study_row import describe_study_row
from brigade.studies.read_last_study_orders import read_last_study_orders
from brigade.studies.read_quota_resumes import read_quota_resumes
from brigade.studies.read_studies import read_studies
from brigade.studies.record_scan_signals import SCAN_KIND
from brigade.studies.study_run_context import STUDY_KIND
from brigade.system.read_configuration import CONFIGURATION_OPTIONAL, read_configuration
from brigade.tick.build_snapshot import ORDER_ENTITY_TYPE
from brigade.tick.describe_heartbeat import describe_heartbeat
from brigade.tick.describe_sleep import describe_sleep
from brigade.tick.describe_study_facts import describe_study_facts
from brigade.tick.is_study_due import is_study_due
from brigade.tick.read_heartbeat import read_heartbeat
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.read_tasks_not_launched import read_tasks_not_launched
from brigade.tick.record_stall import SIGNAL_KIND as STALL_KIND
from brigade.tick.render_sleep_lines import render_sleep_lines
from brigade.waves.describe_account_park_document import describe_account_park_document
from brigade.waves.describe_last_closed_wave import describe_last_closed_wave
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.group_resume_notices import group_resume_notices
from brigade.waves.list_self_resumed_waves import list_self_resumed_waves
from brigade.waves.list_unanswered_logins import list_unanswered_logins
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.read_task_state import PARKED_STATE
from brigade.waves.read_task_states import read_task_states
from brigade.waves.read_wave_pause import read_wave_pause
from brigade.waves.summarize_waves import summarize_waves

DOCUMENT_SCHEMA_VERSION = 1
PAUSED_STATUS = "paused"
ACTIVE_STATUS = "active"
QUOTA_REASON = "quota"
FORGE_ACCOUNT_REASON = "forge_account"
MILLISECONDS_PER_SECOND = 1000
DUE = "due"
NEVER = "never"
FINGERPRINT_SEPARATOR = ":"
QUEUED_STATE = "queued"
WAITING_STATES = (QUEUED_STATE, PARKED_STATE)
MERGED_STATE = "merged"
LIVE_RUN_STATE = "running"


def _is_paused(project: Entity) -> bool:
    return any(field.name == "STATUS" and field.value == PAUSED_STATUS for field in project.fields)


def _describe_project(project: Entity) -> dict:
    return {
        "name": project.name,
        "paused": _is_paused(project),
        "forge": read_project_forge(project),
        "remote": read_project_field(project, "REMOTE"),
        "corpus": read_project_field(project, "CORPUS") is not None,
    }


def _measure_age(instant: datetime, now: datetime) -> int:
    return int((now - instant).total_seconds())


def _describe_wave_halt(
    entries: tuple[LedgerEntry, ...], wave: str, runtime: Runtime, record: ForgeAccountRecord
) -> dict | None:
    pause = read_wave_pause(tuple(entry.event for entry in entries), wave)
    if pause is None:
        return None
    halted = [
        entry.instant
        for entry in entries
        if isinstance(entry.event, (WaveParked, WaveBlocked)) and entry.event.wave == wave
    ]
    is_on_the_account = pause.reason == FORGE_ACCOUNT_REASON
    unanswered = list_unanswered_logins(entries, record) if is_on_the_account else ()
    return {
        **pause.to_document(),
        "since": format_instant(halted[-1]),
        "age_s": _measure_age(halted[-1], runtime.now),
        "unanswered_logins": [login.to_document() for login in unanswered],
    }


def _list_open_waves(entries: tuple[LedgerEntry, ...], runtime: Runtime) -> list[dict]:
    record = read_forge_account_record(runtime.paths.forge_account_file)
    waves = []
    for summary in summarize_waves(entries):
        if not summary.is_open:
            continue
        states = read_task_states(entries, summary.started.wave)
        waves.append(
            {
                "wave": summary.started.wave,
                "project": summary.started.project,
                "branch": summary.started.branch,
                "last_event": summary.last_event,
                "tasks": len(summary.started.tasks),
                "task_states": dict(Counter(states.get(task, QUEUED_STATE) for task in summary.started.tasks)),
                "waiting_tasks": [
                    task for task in summary.started.tasks if states.get(task, QUEUED_STATE) in WAITING_STATES
                ],
                "halt": _describe_wave_halt(entries, summary.started.wave, runtime, record),
            }
        )
    return waves


def _describe_quota(entries: tuple[LedgerEntry, ...], waves: list[dict], runtime: Runtime) -> dict:
    window_hours = read_configuration(runtime, CONFIGURATION_OPTIONAL).quota_window_hours
    return {
        **sum_quota_usage(entries, runtime.now, window_hours),
        "blocked_waves": [
            {"wave": wave["wave"], "project": wave["project"], "resume_at": wave["halt"]["resume_at"]}
            for wave in waves
            if wave["halt"] is not None and wave["halt"]["reason"] == QUOTA_REASON
        ],
    }


def _read_last_order_entries(entries: tuple[LedgerEntry, ...]) -> dict[tuple[str, str], LedgerEntry]:
    return {(entry.event.kind, entry.event.order): entry for entry in entries if isinstance(entry.event, ORDER_EVENTS)}


def _describe_parking(entry: LedgerEntry | None, now: datetime) -> dict | None:
    if entry is None or not isinstance(entry.event, OrderParked):
        return None
    return {"step": entry.event.step, "reason": entry.event.reason, "age_s": _measure_age(entry.instant, now)}


def _list_studies_to_watch(runtime: Runtime) -> list[dict]:
    entries = read_ledger(runtime.paths.state_root).entries
    last_orders = read_last_study_orders(entries)
    last_entries = _read_last_order_entries(entries)
    quota_resumes = read_quota_resumes(runtime.paths.state_root, entries)
    studies = []
    for study in read_studies(runtime):
        last_order = last_orders.get(study.name)
        facts = describe_study_facts(study, last_order, quota_resumes)
        due = is_study_due(facts, runtime.now)
        if due or facts.parked:
            parking = _describe_parking(last_entries.get((STUDY_KIND, study.name)), runtime.now)
            row = describe_study_row(study, last_order)
            studies.append({**row, "project": study.project, "due": due, "parking": parking})
    return studies


def _list_parked_orders(runtime: Runtime, entries: tuple[LedgerEntry, ...]) -> list[dict]:
    last_entries = _read_last_order_entries(entries)
    orders = (
        convert_order(entity)
        for entity in read_entities(runtime.run_process, runtime.paths.config_root, ORDER_ENTITY_TYPE)
    )
    return [
        {
            "name": order.name,
            "recipe": order.recipe,
            "project": order.project,
            "run": last_entries[(order.recipe, order.name)].event.run,
            **parking,
        }
        for order in orders
        if (parking := _describe_parking(last_entries.get((order.recipe, order.name)), runtime.now)) is not None
    ]


def _list_scans(new_signals: list[Signal]) -> list[dict]:
    ages_by_scan: dict[tuple[str, str | None], list[int]] = {}
    for signal in new_signals:
        if signal.kind == SCAN_KIND:
            study = signal.fingerprint.partition(FINGERPRINT_SEPARATOR)[0]
            ages_by_scan.setdefault((study, signal.project), []).append(signal.age_s)
    return [
        {"study": study, "project": project, "signals": len(ages), "oldest_age_s": max(ages)}
        for (study, project), ages in sorted(ages_by_scan.items(), key=lambda item: item[0][0])
    ]


def _list_live_runs(runtime: Runtime) -> list[dict]:
    return [
        {"run": run["run"], "slot": run["slot"], "project": run["project"], "wave": run["wave"], "task": run["task"]}
        for run in list_runs(runtime.paths.state_root)["runs"]
        if run["state"] == LIVE_RUN_STATE
    ]


def _list_awaiting_merge(runtime: Runtime, entries: tuple[LedgerEntry, ...]) -> list[dict]:
    opened: dict[tuple[str, str], LedgerEntry] = {}
    for entry in entries:
        if isinstance(entry.event, MilestonePrOpened):
            opened[(entry.event.project, entry.event.milestone)] = entry
        if isinstance(entry.event, MilestoneClosed):
            opened.pop((entry.event.project, entry.event.milestone), None)
    projects = {project.name: project for project in read_projects(runtime)}
    return [
        {
            "project": project,
            "repository": read_project_field(projects.get(project), "PATH"),
            "milestone": milestone,
            "pr": entry.event.pr,
            "age_s": _measure_age(entry.instant, runtime.now),
        }
        for (project, milestone), entry in opened.items()
    ]


def _list_stalls(new_signals: list[Signal], entries: tuple[LedgerEntry, ...]) -> list[dict]:
    stalls = []
    for signal in new_signals:
        if signal.kind == STALL_KIND:
            wave, task = signal.fingerprint.split(FINGERPRINT_SEPARATOR)[-2:]
            merged = read_task_states(entries, wave).get(task) == MERGED_STATE
            stalls.append({"project": signal.project, "wave": wave, "task": task, "merged": merged})
    return stalls


def _describe_tasks_not_launched(runtime: Runtime) -> dict | None:
    reading = read_tasks_not_launched(runtime.paths.tasks_not_launched_file)
    if reading is None:
        return None
    return {"ts": reading.ts, "tasks": [task.to_document() for task in reading.tasks]}


def _describe_halt(wave: str, pause: dict) -> str:
    if pause["reason"] == FORGE_ACCOUNT_REASON:
        return describe_account_park_document(wave, pause, pause["since"])
    if pause["resume_at"] is None:
        return f"parked on {pause['reason']}"
    return f"blocked on {pause['reason']} until {pause['resume_at']}"


def _render_wave(wave: dict) -> str:
    line = f"wave       {wave['wave']} of {wave['project']}, {wave['last_event']}"
    return line if wave["halt"] is None else f"{line}, {_describe_halt(wave['wave'], wave['halt'])}"


def _render_self_resumed_wave(resumed: dict) -> str:
    parked_for = format_duration(resumed["parked_s"] * MILLISECONDS_PER_SECOND)
    return (
        f"resumed    {resumed['wave']} of {resumed['project']}, by itself at {resumed['resumed_at']},"
        f" after {parked_for} parked on the forge account"
    )


def _render_resume_notice(waves: list[dict]) -> str:
    return "\n".join(
        [
            *(_render_self_resumed_wave(wave) for wave in waves),
            f"dismiss    brigade notice dismiss {waves[0]['notice']}",
        ]
    )


def _render_quota(quota: dict) -> str:
    usage = ", ".join(f"{measure} {tokens}" for measure, tokens in quota["usage"].items())
    return f"quota      over {quota['window_hours']} hours: {usage}; {quota['runs_without_usage']} runs without usage"


def _render_last_tick(last_tick: dict | None) -> str:
    if last_tick is None:
        return NEVER
    return f"{last_tick['ts']}, {last_tick['actions_applied']} actions applied in {last_tick['duration_ms']} ms"


def _render_scan(scan: dict) -> str:
    return f"scan       {scan['study']}, {scan['signals']} new signals, the oldest {render_age(scan['oldest_age_s'])}"


def _render_study(study: dict) -> str:
    return f"study      {study['name']}, {DUE if study['due'] else study['outcome']}"


def _render_order(order: dict) -> str:
    return f"order      {order['name']} of {order['project']}, {describe_parking(order['step'], order['reason'])}"


def _render_text(document: dict) -> str:
    return "\n".join(
        [
            *(
                f"project    {project['name']}, {PAUSED_STATUS if project['paused'] else ACTIVE_STATUS}"
                for project in document["projects"]
            ),
            *(_render_wave(wave) for wave in document["waves"]),
            *(_render_resume_notice(waves) for waves in group_resume_notices(document["self_resumed_waves"])),
            f"inbox      {document['inbox']['new_signals']} new signals",
            *(_render_scan(scan) for scan in document["inbox"]["scans"]),
            _render_quota(document["quota"]),
            f"last tick  {_render_last_tick(document['last_tick'])}",
            *render_sleep_lines(document["sleep"]),
            *(_render_study(study) for study in document["studies"]),
            *(_render_order(order) for order in document["orders"]),
        ]
    )


def status(request: argparse.Namespace, runtime: Runtime) -> dict:
    require_operational_corpus(runtime.paths)
    entries = read_ledger(runtime.paths.state_root).entries
    waves = _list_open_waves(entries, runtime)
    new_signals = [
        signal for signal in read_inbox(runtime.paths.state_root, runtime.now) if signal.status == NEW_STATUS
    ]
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "projects": [_describe_project(project) for project in read_projects(runtime)],
        "waves": waves,
        "self_resumed_waves": list_self_resumed_waves(entries),
        "live_runs": _list_live_runs(runtime),
        "awaiting_merge": _list_awaiting_merge(runtime, entries),
        "inbox": {
            "new_signals": len(new_signals),
            "scans": _list_scans(new_signals),
            "stalls": _list_stalls(new_signals, entries),
        },
        "quota": _describe_quota(entries, waves, runtime),
        "last_tick": describe_heartbeat(read_heartbeat(runtime.paths.heartbeat_file)),
        "sleep": describe_sleep(read_sleep_record(runtime.paths.sleep_record_file)),
        "tasks_not_launched": _describe_tasks_not_launched(runtime),
        "studies": _list_studies_to_watch(runtime),
        "orders": _list_parked_orders(runtime, entries),
        "last_closed_wave": describe_last_closed_wave(entries),
        "last_milestone_reported": describe_last_milestone_reported(entries),
    }


COMMAND = Command(
    path=("status",),
    help="print the Home document: the projects, the open waves, the waves resumed by themselves, the inbox and the scans holding new signals, the quota, the last tick and its sleep, the tasks it did not launch, the studies, the parked orders, the last wave closed and the last milestone reported",
    run=status,
    render_text=_render_text,
)
