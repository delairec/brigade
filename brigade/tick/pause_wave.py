import sys

from brigade.ledger.append_event import append_event
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_parked import WaveParked
from brigade.runtime import Runtime
from brigade.tick.actions import PauseWave
from brigade.waves.list_unanswered_logins import list_unanswered_logins
from brigade.waves.read_forge_account_record import read_forge_account_record
from brigade.waves.report_forge_account_park import report_forge_account_park

CLIENT_LOGIN_REASON = "client_login"
FORGE_ACCOUNT_REASON = "forge_account"


def _halt_wave(action: PauseWave) -> WaveParked | WaveBlocked:
    if action.resume_at is None:
        return WaveParked(wave=action.wave, reason=action.reason)
    return WaveBlocked(wave=action.wave, reason=action.reason, resume_at=action.resume_at)


def pause_wave(runtime: Runtime, action: PauseWave) -> None:
    append_event(runtime.paths, runtime.now, _halt_wave(action))
    if action.reason == CLIENT_LOGIN_REASON:
        sys.stderr.write(
            f"brigade tick: the wave {action.wave} parked: the login of its AI client is lost;"
            f" sign in to the client again, then run brigade wave resume {action.wave}\n"
        )
    if action.reason == FORGE_ACCOUNT_REASON:
        entries = runtime.read_ledger(runtime.paths.state_root).entries
        record = read_forge_account_record(runtime.paths.forge_account_file)
        report_forge_account_park(action.wave, list_unanswered_logins(entries, record))
