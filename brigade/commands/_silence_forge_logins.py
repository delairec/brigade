from collections.abc import Callable

from brigade.commands._read_forge_environment import FORGE_KIND
from brigade.tick.forge_login_silencer import ForgeLoginSilencer


def silence_forge_logins(resolve_plugin: Callable[..., object], logins: frozenset[str]) -> Callable[..., object]:
    def resolve(kind: str, name: str, **options: object) -> object:
        plugin = resolve_plugin(kind, name, **options)
        return ForgeLoginSilencer(plugin, logins) if kind == FORGE_KIND else plugin

    return resolve
