import functools
from collections.abc import Callable

from brigade.commands._read_forge_environment import FORGE_KIND, ForgeSlot, read_forge_environment
from brigade.corpus.read_entities import Entity
from brigade.forge_checks.project_forge import ProjectForge
from brigade.registry.read_project_forge import read_project_forge
from brigade.runtime import Runtime
from brigade.system.parse_configuration import CLI_KEY, Configuration


def equip_project_forge(runtime: Runtime, configuration: Configuration) -> Callable[[Entity], ProjectForge]:
    read_environment = functools.cache(
        lambda forge_name: read_forge_environment(configuration, ForgeSlot(forge_name, CLI_KEY), runtime)
    )

    def equip(project: Entity) -> ProjectForge:
        forge_name = read_project_forge(project)
        return ProjectForge(
            project=project,
            forge=runtime.resolve_plugin(FORGE_KIND, forge_name),
            forge_name=forge_name,
            environment=read_environment(forge_name),
        )

    return equip
