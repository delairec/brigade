import dataclasses
import sys
from collections.abc import Callable
from dataclasses import dataclass

from brigade.ledger.append_event import append_event
from brigade.ledger.wave_parked import WaveParked
from brigade.preflights.run_preflight import PreflightOutcome
from brigade.runtime import Runtime
from brigade.system.check_shapes import FAILED
from brigade.waves.describe_forge_account_exit import describe_forge_account_exit
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.unanswered_login import NOT_GIVEN, UnansweredLogin
from brigade.waves.write_forge_account_record import write_forge_account_record

FORGE_ACCOUNT_REASON = "forge_account"
LOGINS_COLLECTOR = "forge-logins"


@dataclass(frozen=True)
class PreflightedWaveStart:
    preflight: Callable[[], PreflightOutcome]
    start: Callable[[], dict]


def _record_tokenless_logins(runtime: Runtime, outcome: PreflightOutcome) -> tuple[UnansweredLogin, ...]:
    record = read_forge_account_record(runtime.paths.forge_account_file)
    known = {login.login for login in record.unanswered}
    tokenless = tuple(
        UnansweredLogin(login=collected["login"], finding=NOT_GIVEN)
        for collected in outcome.collected[LOGINS_COLLECTOR]["summary"]["logins"]
        if not collected["token"] and collected["login"] not in known
    )
    unanswered = (*record.unanswered, *tokenless)
    write_forge_account_record(runtime.paths.forge_account_file, dataclasses.replace(record, unanswered=unanswered))
    return unanswered


def start_preflighted_wave(runtime: Runtime, demand: PreflightedWaveStart) -> dict:
    outcome = demand.preflight()
    started = demand.start()
    if outcome.result == FAILED:
        wave = started["wave"]
        append_event(runtime.paths, runtime.now, WaveParked(wave=wave, reason=FORGE_ACCOUNT_REASON))
        unanswered = _record_tokenless_logins(runtime, outcome)
        findings = "; ".join(finding for check in outcome.checks for finding in check["findings"])
        sys.stderr.write(
            f"brigade tick: the wave {wave} parked before any run: {findings};"
            f" {describe_forge_account_exit(wave, unanswered)}\n"
        )
    return started
