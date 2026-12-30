from brigade.profiles.act_families import CODE_READ, EDIT, FORMAT, HELP, LINT, MUTATION, OTHER, SCRIPT
from brigade.profiles.name_program import name_program
from brigade.profiles.shell_call import ShellCommand
from brigade.profiles.shell_families import FAMILY_OF_PROGRAM

LONGEST_PROGRAM = 3
HELP_OPTION = "--help"
CHECK_OPTION = "--check"
IN_PLACE_OPTION = "-i"
STREAM_EDITOR = "sed"
MUTATION_MARK = "mutat"
FAMILIES_WRITING_WHAT_THEY_PRINT = (CODE_READ, OTHER)


def _look_up(program: tuple[str, ...]) -> str:
    names = (program[:length] for length in range(LONGEST_PROGRAM, 0, -1))
    return next((FAMILY_OF_PROGRAM[name] for name in names if name in FAMILY_OF_PROGRAM), OTHER)


def _edits_in_place(program: str, words: tuple[str, ...]) -> bool:
    return program == STREAM_EDITOR and any(word.startswith(IN_PLACE_OPTION) for word in words)


def tell_shell_family(command: ShellCommand) -> str:
    if HELP_OPTION in command.words:
        return HELP
    program = name_program(command.words)
    family = _look_up(program)
    if family == FORMAT and CHECK_OPTION in command.words:
        return LINT
    if family == SCRIPT and any(MUTATION_MARK in word for word in program[1:2]):
        return MUTATION
    if _edits_in_place(program[0], command.words):
        return EDIT
    if family in FAMILIES_WRITING_WHAT_THEY_PRINT and command.written_to is not None:
        return EDIT
    return family
