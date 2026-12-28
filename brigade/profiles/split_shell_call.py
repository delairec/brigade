import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass, field

from brigade.profiles.shell_call import ShellCall, ShellCommand

OPERATORS = ";&|()<>\n"
BLANKS = " \t\r"
HEREDOC = re.compile(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1")
COMMENT_LINE = re.compile(r"^\s*#.*$", re.MULTILINE)
COMMENT = "#"
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
VARIABLE = re.compile(r"\$\{?(\w+)\}?")
KEYWORDS = ("if", "then", "elif", "else", "fi", "while", "until", "do", "done", "!", "{", "}", "time")
LOOP_HEADER = "for"
PLACING_WORDS = ("cd", "echo", "printf", "export", "set", "true", ":", "source", ".", "[", "[[", "test", "exit")
KEEPERS = ("tee", "cat")
TEE = "tee"
NO_FILE = "/dev/null"
AND = "&&"


@dataclass
class _Stage:
    words: list[str] = field(default_factory=list)
    written_to: str | None = None


@dataclass
class _Reading:
    pipelines: list[list[_Stage]] = field(default_factory=lambda: [[_Stage()]])
    joints: list[str] = field(default_factory=list)

    @property
    def stage(self) -> _Stage:
        return self.pipelines[-1][-1]


def _drop_heredoc_bodies(text: str) -> str:
    kept = []
    awaited = []
    for line in text.split("\n"):
        if not awaited:
            kept.append(line)
            awaited = [match[2] for match in HEREDOC.finditer(line)]
        elif line.strip() == awaited[0]:
            awaited.pop(0)
    return "\n".join(kept)


def _list_tokens(text: str) -> list[str]:
    readable = COMMENT_LINE.sub("", _drop_heredoc_bodies(text.replace("\\\n", " ")))
    lexer = shlex.shlex(readable, posix=True, punctuation_chars=OPERATORS)
    lexer.whitespace = BLANKS
    lexer.whitespace_split = True
    lexer.commenters = ""
    return list(lexer)


def _is_operator(token: str) -> bool:
    return token != "" and all(character in OPERATORS for character in token)


def _redirect(stage: _Stage, operator: str, tokens: Iterator[str]) -> None:
    descriptor = stage.words.pop() if stage.words and stage.words[-1].isdigit() else None
    target = next(tokens, NO_FILE)
    if ">" in operator and descriptor is None and target != NO_FILE and not target.isdigit():
        stage.written_to = target


def _join(reading: _Reading, operator: str) -> None:
    if "|" in operator.replace("||", ""):
        reading.pipelines[-1].append(_Stage())
        return
    if reading.pipelines[-1] != [_Stage()]:
        reading.joints.append(operator.strip("()\n"))
        reading.pipelines.append([_Stage()])


def _read_pipelines(tokens: list[str]) -> _Reading:
    reading = _Reading()
    remaining = iter(tokens)
    in_comment = False
    for token in remaining:
        in_comment = (in_comment or token == COMMENT) and "\n" not in token
        if in_comment:
            continue
        if not _is_operator(token):
            reading.stage.words.append(token)
        elif "<" in token or ">" in token:
            _redirect(reading.stage, token, remaining)
        else:
            _join(reading, token)
    return reading


def _replace_variables(word: str, variables: dict[str, str]) -> str:
    return VARIABLE.sub(lambda match: variables.get(match[1], match[0]), word)


def _read_words(stage: _Stage, variables: dict[str, str]) -> tuple[str, ...]:
    words = [_replace_variables(word, variables) for word in stage.words]
    while words and (words[0] in KEYWORDS or ASSIGNMENT.fullmatch(words[0])):
        assignment = ASSIGNMENT.fullmatch(words.pop(0))
        if assignment is not None:
            variables[assignment[1]] = assignment[2]
    return () if words[:1] == [LOOP_HEADER] else tuple(words)


def _find_written_file(stages: list[_Stage]) -> str | None:
    copies = [stage.words[-1] for stage in stages[1:] if stage.words[0] == TEE]
    return next((file for file in (stages[0].written_to, *copies) if file is not None), None)


def _describe_command(stages: list[_Stage], variables: dict[str, str]) -> ShellCommand:
    words = _read_words(stages[0], variables)
    read_stages = [stage for stage in stages if stage.words]
    written_to = _find_written_file(read_stages) if words else None
    return ShellCommand(
        words=words,
        written_to=None if written_to is None else _replace_variables(written_to, variables),
        filtered=any(stage.words[0] not in KEEPERS for stage in read_stages[1:]),
    )


def _only_places(command: ShellCommand) -> bool:
    return command.words[0] in PLACING_WORDS and command.written_to is None


def split_shell_call(text: str, variables: dict[str, str]) -> ShellCall | None:
    try:
        reading = _read_pipelines(_list_tokens(text))
    except ValueError:
        return None
    known = dict(variables)
    described = [_describe_command(stages, known) for stages in reading.pipelines]
    commands = [command for command in described if command.words]
    working = [command for command in commands if not _only_places(command)]
    last_joint = len(reading.joints) - (not reading.pipelines[-1][0].words)
    return ShellCall(
        commands=tuple(working or commands), chained=all(joint == AND for joint in reading.joints[:last_joint])
    )
