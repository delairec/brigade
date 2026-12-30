from brigade.profiles.act_families import CODE_READ, EDIT, MUTATION, OTHER, SEARCH, TEST, TEXT, WAIT
from brigade.profiles.act_places import ActPlaces
from brigade.profiles.aim_family import PROGRESS_STEM, aim_family
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.shell_call import ShellCall, ShellCommand
from brigade.profiles.split_shell_call import split_shell_call
from brigade.profiles.tell_shell_family import tell_shell_family
from brigade.system.paths import PROGRESS_FILE_VARIABLE, RUN_DIRECTORY_VARIABLE
from brigade.system.recorded_acts_answer import RecordedAct

SHELL_SHAPE = "shell"
FAMILY_OF_SHAPE = {"read": CODE_READ, "search": SEARCH, "edit": EDIT, "wait": WAIT, "text": TEXT, "other": OTHER}
NO_COMMAND = ShellCall(commands=(), chained=True, chains=())
MUTATED_FAMILIES = (EDIT, TEST)


def _list_targets(command: ShellCommand, family: str) -> tuple[str, ...]:
    writes_a_file = family == EDIT and command.written_to is not None
    return (*command.words[1:], command.written_to) if writes_a_file else command.words[1:]


def _undoes_a_tested_change(families: tuple[str, ...]) -> bool:
    if TEST not in families:
        return False
    tested_at = families.index(TEST)
    return EDIT in families[:tested_at] and EDIT in families[tested_at:]


def _classify_commands(commands: tuple[ShellCommand, ...], places: ActPlaces) -> tuple[str, ...]:
    families = tuple(tell_shell_family(command) for command in commands)
    mutated_families = MUTATED_FAMILIES if _undoes_a_tested_change(families) else ()
    return tuple(
        MUTATION if family in mutated_families else aim_family(family, _list_targets(command, family), places)
        for command, family in zip(commands, families, strict=True)
    )


def classify_act(act: RecordedAct, places: ActPlaces) -> ClassifiedAct:
    if act.shape != SHELL_SHAPE:
        targets = () if act.target is None else (act.target,)
        family = aim_family(FAMILY_OF_SHAPE[act.shape], targets, places)
        return ClassifiedAct(act=act, families=(family,), call=NO_COMMAND)
    variables = {
        RUN_DIRECTORY_VARIABLE: places.run_directory,
        PROGRESS_FILE_VARIABLE: f"{places.run_directory}/{PROGRESS_STEM}",
    }
    call = split_shell_call(act.command or "", variables)
    if call is None or not call.commands:
        return ClassifiedAct(act=act, families=(OTHER,), call=NO_COMMAND)
    return ClassifiedAct(act=act, families=_classify_commands(call.commands, places), call=call)
