from collections.abc import Callable
from dataclasses import dataclass

from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration
from brigade.tick.digest_configuration import digest_configuration
from brigade.tick.read_sleep_record import read_sleep_record


@dataclass(frozen=True)
class TickOpening:
    configuration: Configuration
    configuration_digest: str | None
    commands_run: int
    known_entries: int


def open_full_tick(runtime: Runtime, read_settings: Callable[[], Configuration]) -> TickOpening:
    configuration_digest = digest_configuration(runtime.paths)
    return TickOpening(
        configuration=read_settings(),
        configuration_digest=configuration_digest,
        commands_run=read_sleep_record(runtime.paths.sleep_record_file).commands_run,
        known_entries=len(runtime.read_ledger(runtime.paths.state_root).entries),
    )
