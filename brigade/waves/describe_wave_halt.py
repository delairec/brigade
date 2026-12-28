from brigade.ledger.format_instant import format_instant
from brigade.waves.read_wave_pause import WavePause

FORGE_ACCOUNT_REASON = "forge_account"


def describe_wave_halt(wave: str, halt: WavePause) -> str:
    if halt.reason == FORGE_ACCOUNT_REASON:
        return (
            f"wave {wave} parked: {halt.reason}; it resumes by itself once the forge account answers,"
            f" or by brigade wave resume {wave}"
        )
    if halt.resume_at is None:
        return f"wave {wave} parked: {halt.reason}; it waits for brigade wave resume {wave}"
    return f"wave {wave} blocked until {format_instant(halt.resume_at)}: {halt.reason}"
