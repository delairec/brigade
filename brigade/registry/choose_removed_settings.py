from collections.abc import Callable

from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import UsageError
from brigade.registry.list_project_settings import list_project_settings

KEEP_ALL = "keep all"
SELECT = "select"
DISCARD_ALL = "discard all"
FIELD_NAME_WIDTH = 12
SELECTION_QUESTION = "Numbers to keep, separated by commas, as 1,3: "
NOTHING_REMOVED = ()


def _render_question(project: Entity, settings: tuple[EntityField, ...]) -> str:
    entries = "".join(
        f"{number:>3}  {setting.name:<{FIELD_NAME_WIDTH}}{setting.value}\n"
        for number, setting in enumerate(settings, start=1)
    )
    return (
        f"@PROJECT.{project.name} holds these settings:\n{entries}"
        f"Settings: {KEEP_ALL}, {SELECT} or {DISCARD_ALL} [{KEEP_ALL}]: "
    )


def _select_removed(
    settings: tuple[EntityField, ...], ask_on_terminal: Callable[[str], str | None]
) -> tuple[EntityField, ...]:
    selection = ask_on_terminal(SELECTION_QUESTION)
    kept = {number.strip() for number in selection.split(",")}
    numbered = {str(number): setting for number, setting in enumerate(settings, start=1)}
    if not kept <= numbered.keys():
        raise UsageError(f"'{selection}' is not a list of numbers from 1 to {len(settings)}, separated by commas")
    return tuple(setting for number, setting in numbered.items() if number not in kept)


def choose_removed_settings(project: Entity, ask_on_terminal: Callable[[str], str | None]) -> tuple[EntityField, ...]:
    settings = list_project_settings(project)
    if not settings:
        return NOTHING_REMOVED
    answer = ask_on_terminal(_render_question(project, settings)) or KEEP_ALL
    if answer == KEEP_ALL:
        return NOTHING_REMOVED
    if answer == DISCARD_ALL:
        return settings
    if answer != SELECT:
        raise UsageError(f"'{answer}' is not an answer: {KEEP_ALL}, {SELECT} or {DISCARD_ALL}")
    return _select_removed(settings, ask_on_terminal)
