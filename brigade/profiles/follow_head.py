import re

from brigade.profiles.name_program import name_program
from brigade.profiles.shell_call import ShellCommand

UNKNOWN_HEAD = None
COMMITTED = re.compile(r"^\[[^\]]* ([0-9a-f]{7,40})\] ", re.MULTILINE)
LOGGED = re.compile(r"^(?:commit )?([0-9a-f]{7,40})\b", re.MULTILINE)
SHOWN = re.compile(r"^([0-9a-f]{7,40})$", re.MULTILINE)
COMMIT = "git commit"
COMMANDS_SHOWING_THE_HEAD = {"git log": LOGGED, "git rev-parse HEAD": SHOWN}
COMMANDS_MOVING_THE_HEAD = (
    "git rebase",
    "git reset",
    "git checkout",
    "git switch",
    "git merge",
    "git cherry-pick",
    "git revert",
    "git pull",
)


def _find_commit(pattern: re.Pattern, output: str, default: str | None) -> str | None:
    match = pattern.search(output)
    return default if match is None else match[1]


def follow_head(head: str | None, command: ShellCommand, output: str) -> str | None:
    program = name_program(command.words)
    subcommand = " ".join(program[:2])
    if subcommand == COMMIT:
        return _find_commit(COMMITTED, output, UNKNOWN_HEAD)
    shown_by = COMMANDS_SHOWING_THE_HEAD.get(" ".join(program))
    if shown_by is not None:
        return _find_commit(shown_by, output, head)
    if subcommand in COMMANDS_MOVING_THE_HEAD:
        return UNKNOWN_HEAD
    return head
