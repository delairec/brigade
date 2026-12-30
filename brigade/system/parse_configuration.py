from dataclasses import dataclass, field
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.find_retired_configuration_keys import find_retired_configuration_keys
from brigade.system.name_toml_type import name_toml_type
from brigade.system.read_configuration_document import read_configuration_document
from brigade.system.read_dashboard_port import DASHBOARD_PORT_BY_DEFAULT, DASHBOARD_PORT_KEY, read_dashboard_port
from brigade.system.read_journal_poll import JOURNAL_POLL_BY_DEFAULT_S, JOURNAL_POLL_KEY, read_journal_poll
from brigade.system.read_quota_window import QUOTA_WINDOW_BY_DEFAULT_H, QUOTA_WINDOW_KEY, read_quota_window
from brigade.system.read_runs_kept import RUNS_KEPT_BY_DEFAULT, RUNS_KEPT_KEY, read_runs_kept
from brigade.system.read_stall_after import STALL_AFTER_BY_DEFAULT_MIN, STALL_AFTER_KEY, read_stall_after
from brigade.system.read_study_runs import STUDY_RUNS_BY_DEFAULT, STUDY_RUNS_KEY, read_study_runs
from brigade.system.read_tick_stale_after import (
    TICK_STALE_AFTER_BY_DEFAULT_MIN,
    TICK_STALE_AFTER_KEY,
    read_tick_stale_after,
)
from brigade.system.read_tools_table import TOOLS_KEY, read_tools_table
from brigade.system.read_trail_days import TRAIL_DAYS_BY_DEFAULT, TRAIL_DAYS_KEY, read_trail_days

STRING_KEYS = ("client", "scheduler", "instructions", "progress_form", "worktree_root", "ide_link")
PROGRESS_FORM_BY_DEFAULT = "awawa"
REFS_CACHE_MB_KEY = "refs_cache_mb"
REASONING_LEVELS = ("deepest", "deep", "standard", "light")
REASONING_ROW_KEYS = ("model", "effort")
SECONDS_PER_TURN_KEY = "seconds_per_turn"
SECONDS_PER_TURN_BY_DEFAULT = 30
SOFT_LIMIT_MARGIN_KEY = "soft_limit_margin_s"
SOFT_LIMIT_MARGIN_BY_DEFAULT_S = 120
SLOTS = ("plan", "build", "review", "remediate", "rebase", "report", "triage", "rules", "explore")
CLI_KEY = "cli"
FORGE_ACCOUNTS_KEY = "forge_accounts"
FORGE_ACCOUNT_KEYS = (*SLOTS, CLI_KEY)
SLOT_CLIENTS_KEY = "slot_clients"
PROCEDURES_KEY = "procedures"
PROCEDURE_SLOTS = ("build",)
FORGE_ATTEMPTS_KEY = "forge_attempts"
FORGE_ATTEMPTS_BY_DEFAULT = 3
FEWEST_FORGE_ATTEMPTS = 1
ATTRIBUTION_KEY = "attribution"
REASONING_KEY = "reasoning"
FALLBACK_KEY = "fallback"
FALLBACK_CLIENT_KEY = "client"
FALLBACK_KEYS = (FALLBACK_CLIENT_KEY, REASONING_KEY)


@dataclass(frozen=True)
class ReasoningRow:
    model: str
    effort: str


@dataclass(frozen=True)
class Fallback:
    client: str
    reasoning: dict


@dataclass(frozen=True)
class Configuration:
    client: str | None = None
    scheduler: str | None = None
    instructions: str | None = None
    progress_form: str = PROGRESS_FORM_BY_DEFAULT
    refs_cache_mb: int = 1024
    reasoning: dict = field(default_factory=dict)
    clients: dict = field(default_factory=dict)
    slots: dict = field(default_factory=dict)
    slot_clients: dict = field(default_factory=dict)
    procedures: dict = field(default_factory=dict)
    seconds_per_turn: int | float = SECONDS_PER_TURN_BY_DEFAULT
    soft_limit_margin_s: int | float = SOFT_LIMIT_MARGIN_BY_DEFAULT_S
    trail_days: int = TRAIL_DAYS_BY_DEFAULT
    runs_kept: int = RUNS_KEPT_BY_DEFAULT
    study_runs: int = STUDY_RUNS_BY_DEFAULT
    stall_after: int = STALL_AFTER_BY_DEFAULT_MIN
    tick_stale_after: int = TICK_STALE_AFTER_BY_DEFAULT_MIN
    log_poll_s: int | float = JOURNAL_POLL_BY_DEFAULT_S
    findings: tuple[str, ...] = ()
    forge_accounts: dict = field(default_factory=dict)
    forge_attempts: int = FORGE_ATTEMPTS_BY_DEFAULT
    worktree_root: str | None = None
    attribution: tuple[str, ...] | None = None
    dashboard_port: int = DASHBOARD_PORT_BY_DEFAULT
    ide_link: str = ""
    quota_window_hours: int = QUOTA_WINDOW_BY_DEFAULT_H
    fallback: Fallback | None = None
    tools: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExpectedType:
    kind: type
    description: str


TABLE = ExpectedType(kind=dict, description="a table")
STRING = ExpectedType(kind=str, description="a string")
ARRAY = ExpectedType(kind=list, description="an array")


def _require(value, expected: ExpectedType, location: str, path: Path):
    if not isinstance(value, expected.kind):
        raise BrigadeError(f"{location} is {name_toml_type(value)}, not {expected.description}, in {path}")
    return value


def _refuse_unknown_keys(table: dict, known_keys: tuple, prefix: str, path: Path) -> None:
    for key in table:
        if key not in known_keys:
            raise BrigadeError(f"unknown key {prefix}{key} in {path}")


def _read_reasoning_row(row, location: str, path: Path) -> ReasoningRow:
    _require(row, TABLE, location, path)
    _refuse_unknown_keys(row, REASONING_ROW_KEYS, f"{location}.", path)
    for key in REASONING_ROW_KEYS:
        if key not in row:
            raise BrigadeError(f"{location} lacks {key} in {path}")
        _require(row[key], STRING, f"{location}.{key}", path)
    return ReasoningRow(model=row["model"], effort=row["effort"])


def _read_reasoning(table, location: str, path: Path) -> dict:
    _require(table, TABLE, location, path)
    _refuse_unknown_keys(table, REASONING_LEVELS, f"{location}.", path)
    return {level: _read_reasoning_row(row, f"{location}.{level}", path) for level, row in table.items()}


def _read_fallback(document: dict, path: Path) -> Fallback | None:
    if FALLBACK_KEY not in document:
        return None
    table = _require(document[FALLBACK_KEY], TABLE, FALLBACK_KEY, path)
    _refuse_unknown_keys(table, FALLBACK_KEYS, f"{FALLBACK_KEY}.", path)
    if FALLBACK_CLIENT_KEY not in table:
        raise BrigadeError(f"{FALLBACK_KEY} lacks {FALLBACK_CLIENT_KEY} in {path}")
    return Fallback(
        client=_require(table[FALLBACK_CLIENT_KEY], STRING, f"{FALLBACK_KEY}.{FALLBACK_CLIENT_KEY}", path),
        reasoning=_read_reasoning(table.get(REASONING_KEY, {}), f"{FALLBACK_KEY}.{REASONING_KEY}", path),
    )


def _read_client_settings(settings, name: str, path: Path) -> dict:
    location = f"clients.{name}"
    _require(settings, TABLE, location, path)
    for key, value in settings.items():
        _require(value, STRING, f"{location}.{key}", path)
    return dict(settings)


def _read_clients(table, path: Path) -> dict:
    _require(table, TABLE, "clients", path)
    return {name: _read_client_settings(settings, name, path) for name, settings in table.items()}


def _read_slots(table, path: Path) -> dict:
    _require(table, TABLE, "slots", path)
    _refuse_unknown_keys(table, SLOTS, "slots.", path)
    return {slot: _require(name, STRING, f"slots.{slot}", path) for slot, name in table.items()}


def _read_forge_accounts(table, path: Path) -> dict:
    _require(table, TABLE, FORGE_ACCOUNTS_KEY, path)
    _refuse_unknown_keys(table, FORGE_ACCOUNT_KEYS, f"{FORGE_ACCOUNTS_KEY}.", path)
    return {key: _require(login, STRING, f"{FORGE_ACCOUNTS_KEY}.{key}", path) for key, login in table.items()}


def _read_slot_clients(table, path: Path) -> dict:
    _require(table, TABLE, SLOT_CLIENTS_KEY, path)
    _refuse_unknown_keys(table, SLOTS, f"{SLOT_CLIENTS_KEY}.", path)
    return {slot: _require(client, STRING, f"{SLOT_CLIENTS_KEY}.{slot}", path) for slot, client in table.items()}


def _read_procedures(table, path: Path) -> dict:
    _require(table, TABLE, PROCEDURES_KEY, path)
    _refuse_unknown_keys(table, PROCEDURE_SLOTS, f"{PROCEDURES_KEY}.", path)
    return {slot: _require(procedure, STRING, f"{PROCEDURES_KEY}.{slot}", path) for slot, procedure in table.items()}


def _read_forge_attempts(document: dict, path: Path) -> int:
    value = document.get(FORGE_ATTEMPTS_KEY, FORGE_ATTEMPTS_BY_DEFAULT)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BrigadeError(f"{FORGE_ATTEMPTS_KEY} is {name_toml_type(value)}, not an integer, in {path}")
    if value < FEWEST_FORGE_ATTEMPTS:
        raise BrigadeError(f"{FORGE_ATTEMPTS_KEY} is {value}, not {FEWEST_FORGE_ATTEMPTS} or more, in {path}")
    return value


def _read_refs_cache_mb(document: dict, path: Path) -> int:
    value = document.get(REFS_CACHE_MB_KEY, Configuration.refs_cache_mb)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BrigadeError(f"{REFS_CACHE_MB_KEY} is {name_toml_type(value)}, not an integer, in {path}")
    if value < 0:
        raise BrigadeError(f"{REFS_CACHE_MB_KEY} is {value}, not 0 or more, in {path}")
    return value


def _read_positive_number(document: dict, key: str, default: int, path: Path) -> int | float:
    value = document.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BrigadeError(f"{key} is {name_toml_type(value)}, not a number, in {path}")
    if value <= 0:
        raise BrigadeError(f"{key} is {value}, not a positive number, in {path}")
    return value


def _read_attribution(document: dict, path: Path) -> tuple[str, ...] | None:
    if ATTRIBUTION_KEY not in document:
        return None
    lines = _require(document[ATTRIBUTION_KEY], ARRAY, ATTRIBUTION_KEY, path)
    return tuple(_require(line, STRING, f"{ATTRIBUTION_KEY}[{index}]", path) for index, line in enumerate(lines))


KNOWN_KEYS = (
    *STRING_KEYS,
    REFS_CACHE_MB_KEY,
    REASONING_KEY,
    "clients",
    "slots",
    SLOT_CLIENTS_KEY,
    PROCEDURES_KEY,
    SECONDS_PER_TURN_KEY,
    SOFT_LIMIT_MARGIN_KEY,
    TRAIL_DAYS_KEY,
    RUNS_KEPT_KEY,
    STUDY_RUNS_KEY,
    STALL_AFTER_KEY,
    TICK_STALE_AFTER_KEY,
    JOURNAL_POLL_KEY,
    FORGE_ACCOUNTS_KEY,
    FORGE_ATTEMPTS_KEY,
    ATTRIBUTION_KEY,
    DASHBOARD_PORT_KEY,
    QUOTA_WINDOW_KEY,
    FALLBACK_KEY,
    TOOLS_KEY,
)


def _refuse_retired_keys(document: dict, path: Path) -> None:
    for name in find_retired_configuration_keys(document):
        raise BrigadeError(f"the key {name.old} is now named {name.new} in {path}")


def _read_known_keys(path: Path) -> dict:
    document = read_configuration_document(path)
    _refuse_retired_keys(document, path)
    _refuse_unknown_keys(document, KNOWN_KEYS, "", path)
    return document


def _read_strings(document: dict, path: Path) -> dict:
    return {key: _require(document[key], STRING, key, path) for key in STRING_KEYS if key in document}


def _read_tables_by_slot(document: dict, path: Path) -> dict:
    return {
        "slots": _read_slots(document.get("slots", {}), path),
        "slot_clients": _read_slot_clients(document.get(SLOT_CLIENTS_KEY, {}), path),
        "procedures": _read_procedures(document.get(PROCEDURES_KEY, {}), path),
    }


def parse_configuration(path: Path) -> Configuration:
    document = _read_known_keys(path)
    strings = _read_strings(document, path)
    log_poll_s, findings = read_journal_poll(document, path)
    return Configuration(
        **strings,
        refs_cache_mb=_read_refs_cache_mb(document, path),
        reasoning=_read_reasoning(document.get(REASONING_KEY, {}), REASONING_KEY, path),
        clients=_read_clients(document.get("clients", {}), path),
        **_read_tables_by_slot(document, path),
        seconds_per_turn=_read_positive_number(document, SECONDS_PER_TURN_KEY, SECONDS_PER_TURN_BY_DEFAULT, path),
        soft_limit_margin_s=_read_positive_number(
            document, SOFT_LIMIT_MARGIN_KEY, SOFT_LIMIT_MARGIN_BY_DEFAULT_S, path
        ),
        trail_days=read_trail_days(document, path),
        runs_kept=read_runs_kept(document, path),
        study_runs=read_study_runs(document, path),
        stall_after=read_stall_after(document, path),
        tick_stale_after=read_tick_stale_after(document, path),
        log_poll_s=log_poll_s,
        findings=findings,
        forge_accounts=_read_forge_accounts(document.get(FORGE_ACCOUNTS_KEY, {}), path),
        forge_attempts=_read_forge_attempts(document, path),
        attribution=_read_attribution(document, path),
        dashboard_port=read_dashboard_port(document, path),
        quota_window_hours=read_quota_window(document, path),
        fallback=_read_fallback(document, path),
        tools=read_tools_table(document, path),
    )
