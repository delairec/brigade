from collections.abc import Callable

from brigade.commands._read_forge_environment import FORGE_KIND
from brigade.forge_checks.check_runs_observer import CheckRunsObserver
from brigade.forge_checks.observed_check_run import ObservedCheckRun
from brigade.forge_checks.required_checks_keeper import RequiredChecksKeeper


def keep_check_readings(
    resolve_plugin: Callable[..., object], observed: dict[ObservedCheckRun, None]
) -> Callable[..., object]:
    forges: dict[str, CheckRunsObserver] = {}

    def resolve(kind: str, name: str, **options: object) -> object:
        if kind != FORGE_KIND:
            return resolve_plugin(kind, name, **options)
        if name not in forges:
            forges[name] = CheckRunsObserver(RequiredChecksKeeper(resolve_plugin(kind, name, **options)), observed)
        return forges[name]

    return resolve
