import dataclasses
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from brigade.ledger.append_event import append_event
from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.runtime import Runtime
from brigade.waves.ask_bound_logins import AskedLogins, BoundLogins, ask_bound_logins
from brigade.waves.forge_account_record import ForgeAccountRecord
from brigade.waves.is_forge_account_unavailable import is_forge_account_unavailable
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.read_wave_pause import read_wave_pause
from brigade.waves.report_forge_account_park import report_forge_account_park
from brigade.waves.summarize_waves import summarize_waves
from brigade.waves.unanswered_login import REFUSED, UnansweredLogin
from brigade.waves.write_forge_account_record import write_forge_account_record

FORGE_ACCOUNT_REASON = "forge_account"
NOT_PAUSED = None
NO_LOGIN_HELD = frozenset()


@dataclass(frozen=True)
class ForgeAccountDemand:
    logins: tuple[str, ...]
    resolve_forges: Callable[[], Mapping[str, object]]


@dataclass(frozen=True)
class SettledForgeAccount:
    unanswered: tuple[UnansweredLogin, ...] = ()
    recorded: int = 0


@dataclass(frozen=True)
class _Standing:
    record: ForgeAccountRecord
    unavailabilities: int
    parked: tuple[str, ...]
    to_park: tuple[str, ...]


def _list_open_waves_paused_on(entries: tuple[LedgerEntry, ...], reason: str | None) -> tuple[str, ...]:
    events = tuple(entry.event for entry in entries)
    return tuple(
        summary.started.wave
        for summary in summarize_waves(entries)
        if summary.is_open and getattr(read_wave_pause(events, summary.started.wave), "reason", NOT_PAUSED) == reason
    )


def _list_refused_logins(record: ForgeAccountRecord) -> frozenset[str]:
    return frozenset(login.login for login in record.unanswered if login.finding == REFUSED)


def _forget_the_findings(runtime: Runtime, record: ForgeAccountRecord) -> None:
    if record.unanswered:
        write_forge_account_record(runtime.paths.forge_account_file, dataclasses.replace(record, unanswered=()))


def _keep_parked(runtime: Runtime, standing: _Standing, asked: AskedLogins) -> SettledForgeAccount:
    write_forge_account_record(
        runtime.paths.forge_account_file,
        dataclasses.replace(standing.record, unanswered=asked.unanswered, refused_tokens=asked.refused_tokens),
    )
    for wave in standing.to_park:
        append_event(runtime.paths, runtime.now, WaveParked(wave=wave, reason=FORGE_ACCOUNT_REASON))
    for wave in (*standing.parked, *standing.to_park):
        report_forge_account_park(wave, asked.unanswered)
    return SettledForgeAccount(unanswered=asked.unanswered, recorded=len(standing.to_park))


def _resume(runtime: Runtime, standing: _Standing) -> SettledForgeAccount:
    write_forge_account_record(
        runtime.paths.forge_account_file,
        dataclasses.replace(standing.record, unavailabilities_answered=standing.unavailabilities, unanswered=()),
    )
    for wave in standing.parked:
        append_event(runtime.paths, runtime.now, WaveResumed(wave=wave, reason=FORGE_ACCOUNT_REASON, by_tick=True))
        sys.stderr.write(f"brigade tick: the wave {wave} resumed: the forge account answers again\n")
    return SettledForgeAccount(recorded=len(standing.parked))


def settle_forge_account(runtime: Runtime, demand: ForgeAccountDemand) -> SettledForgeAccount:
    entries = runtime.read_ledger(runtime.paths.state_root).entries
    record = read_forge_account_record(runtime.paths.forge_account_file)
    parked = _list_open_waves_paused_on(entries, FORGE_ACCOUNT_REASON)
    unavailable = is_forge_account_unavailable(entries, record)
    if not parked and not unavailable:
        _forget_the_findings(runtime, record)
        return SettledForgeAccount()
    asked = ask_bound_logins(
        BoundLogins(
            logins=demand.logins,
            forges=demand.resolve_forges(),
            held_logins=_list_refused_logins(record) if parked else NO_LOGIN_HELD,
            refused_tokens=record.refused_tokens,
        ),
        runtime,
    )
    standing = _Standing(
        record=record,
        unavailabilities=sum(isinstance(entry.event, ForgeAccountUnavailable) for entry in entries),
        parked=parked,
        to_park=_list_open_waves_paused_on(entries, NOT_PAUSED) if unavailable else (),
    )
    return _keep_parked(runtime, standing, asked) if asked.unanswered else _resume(runtime, standing)
