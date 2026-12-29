import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from itertools import accumulate

from brigade.profiles.shell_call import ShellCall, ShellCommand

QUOTED = r"""'[^']*'|"(?:\\.|[^"\\])*"|\\."""
NESTED_SUBSTITUTIONS = 5


def _match_parentheses(levels: int) -> str:
    nested = f"|{_match_parentheses(levels - 1)}" if levels else ""
    return rf"""\((?:{QUOTED}|[^()'"\\]{nested})*+\)"""


SUBSTITUTION = rf"\${_match_parentheses(NESTED_SUBSTITUTIONS)}"
TOKEN = re.compile(
    rf"(?P<operator>[;&|<>\n]*[<>]\(|[()]|[;&|<>\n]+)|\#[^\n]*|(?:{QUOTED}|{SUBSTITUTION}|[^ \t\r;&|()<>\n])+"
)
QUOTED_OR_SUBSTITUTED = re.compile(rf"{QUOTED}|(?P<substitution>{SUBSTITUTION})")
HEREDOC = re.compile(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1")
COMMENT = "#"
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
VARIABLE = re.compile(r"\$\{?(\w+)\}?")
KEYWORDS = ("if", "then", "elif", "else", "fi", "while", "until", "do", "done", "esac", "!", "{", "}", "time")
GROUP_OPENING = "("
GROUP_ENDS = {
    GROUP_OPENING: ")",
    "{": "}",
    "if": "fi",
    "case": "esac",
    "for": "done",
    "while": "done",
    "until": "done",
}
PARENTHESES = (GROUP_OPENING, GROUP_ENDS[GROUP_OPENING])
FIRST_PIPELINE = 0
LOOP_HEADER = "for"
PLACING_WORDS = ("cd", "echo", "printf", "export", "set", "true", ":", "source", ".", "[", "[[", "test", "exit")
KEEPERS = ("tee", "cat")
TEE = "tee"
NO_FILE = "/dev/null"
AND = "&&"
BACKGROUND = "&"
SEPARATORS_OF_NO_JOINT = "()\n"


@dataclass(frozen=True)
class _Token:
    text: str
    is_operator: bool
    substitutions: tuple[str, ...] = ()


@dataclass
class _Stage:
    words: list[str] = field(default_factory=list)
    substitutions: list[str] = field(default_factory=list)
    written_to: str | None = None


@dataclass(frozen=True)
class _OpenGroup:
    end: str
    first_pipeline: int


@dataclass
class _Reading:
    pipelines: list[list[_Stage]] = field(default_factory=lambda: [[_Stage()]])
    joints: list[str] = field(default_factory=list)
    open_groups: list[_OpenGroup] = field(default_factory=list)
    first_pipeline_by_group_end: dict[int, int] = field(default_factory=dict)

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


def _quote_substitution(match: re.Match[str]) -> str:
    return match[0] if match["substitution"] is None else shlex.quote(match[0])


def _read_token(match: re.Match[str]) -> _Token:
    if match["operator"]:
        return _Token(match[0], is_operator=True)
    substitutions = [part["substitution"] for part in QUOTED_OR_SUBSTITUTED.finditer(match[0]) if part["substitution"]]
    return _Token(
        text=shlex.split(QUOTED_OR_SUBSTITUTED.sub(_quote_substitution, match[0]))[0],
        is_operator=False,
        substitutions=tuple(substitution[len("$(") : -len(")")] for substitution in substitutions),
    )


def _list_tokens(text: str) -> list[_Token]:
    readable = _drop_heredoc_bodies(text.replace("\\\n", " "))
    return [_read_token(match) for match in TOKEN.finditer(readable) if not match[0].startswith(COMMENT)]


def _redirect(stage: _Stage, operator: str, tokens: Iterator[_Token]) -> None:
    descriptor = stage.words.pop() if stage.words and stage.words[-1].isdigit() else None
    target = next(tokens, _Token(NO_FILE, is_operator=False))
    stage.substitutions.extend(target.substitutions)
    if ">" in operator and descriptor is None and target.text != NO_FILE and not target.text.isdigit():
        stage.written_to = target.text


def _join(reading: _Reading, operator: str) -> None:
    if "|" in operator.replace("||", ""):
        reading.pipelines[-1].append(_Stage())
        return
    joint = operator.strip(SEPARATORS_OF_NO_JOINT)
    if reading.pipelines[-1] != [_Stage()]:
        reading.joints.append(joint)
        reading.pipelines.append([_Stage()])
    elif reading.joints:
        reading.joints[-1] += joint


def _follow_groups(reading: _Reading, word: str) -> None:
    position = len(reading.pipelines) - 1
    if word in GROUP_ENDS:
        reading.open_groups.append(_OpenGroup(end=GROUP_ENDS[word], first_pipeline=position))
    elif word in GROUP_ENDS.values():
        ends_the_last = bool(reading.open_groups) and reading.open_groups[-1].end == word
        first = reading.open_groups.pop().first_pipeline if ends_the_last else FIRST_PIPELINE
        reading.first_pipeline_by_group_end[position] = first


def _read_word(reading: _Reading, token: _Token) -> None:
    if all(word in KEYWORDS for word in reading.stage.words):
        _follow_groups(reading, token.text)
    reading.stage.words.append(token.text)
    reading.stage.substitutions.extend(token.substitutions)


def _read_parenthesis(reading: _Reading, parenthesis: str) -> None:
    is_piped_into = len(reading.pipelines[-1]) > 1 and not reading.stage.words
    if parenthesis == GROUP_OPENING and is_piped_into:
        reading.stage.words.append(GROUP_OPENING)
    _join(reading, parenthesis)
    _follow_groups(reading, parenthesis)


def _read_pipelines(tokens: list[_Token]) -> _Reading:
    reading = _Reading()
    remaining = iter(tokens)
    for token in remaining:
        if not token.is_operator:
            _read_word(reading, token)
        elif token.text in PARENTHESES:
            _read_parenthesis(reading, token.text)
        elif "<" in token.text or ">" in token.text:
            _redirect(reading.stage, token.text, remaining)
        else:
            _join(reading, token.text)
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


def _find_written_file(first: _Stage, later: list[_Stage]) -> str | None:
    copies = [stage.words[-1] for stage in later if stage.words[0] == TEE]
    files = (first.written_to, *copies, *(stage.written_to for stage in later))
    return next((file for file in files if file is not None), None)


def _describe_command(stages: list[_Stage], variables: dict[str, str]) -> ShellCommand:
    later = [stage for stage in stages[1:] if stage.words]
    written_to = _find_written_file(stages[0], later)
    return ShellCommand(
        words=_read_words(stages[0], variables),
        written_to=None if written_to is None else _replace_variables(written_to, variables),
        filtered=any(stage.words[0] not in KEEPERS for stage in later),
    )


def _describe_pipeline(stages: list[_Stage], variables: dict[str, str]) -> list[ShellCommand]:
    substituted = [
        replace(command, filtered=True)
        for stage in stages
        for text in stage.substitutions
        for _, command in _describe_commands(_read_pipelines(_list_tokens(text)), dict(variables))
    ]
    return [*substituted, _describe_command(stages, variables)]


def _place_in_group(command: ShellCommand, group: ShellCommand) -> ShellCommand:
    if command.printed_to is not None:
        return command
    return replace(command, group_written_to=group.written_to, filtered=command.filtered or group.filtered)


def _place_in_groups(reading: _Reading, described: list[list[ShellCommand]]) -> list[list[ShellCommand]]:
    placed = list(described)
    for end, first in reading.first_pipeline_by_group_end.items():
        group = placed[end][-1]
        if not group.words:
            placed[first:end] = [[_place_in_group(command, group) for command in own] for own in placed[first:end]]
    return placed


def _describe_commands(reading: _Reading, variables: dict[str, str]) -> list[tuple[int, ShellCommand]]:
    chains = accumulate((joint != AND for joint in reading.joints), initial=0)
    described = [_describe_pipeline(stages, variables) for stages in reading.pipelines]
    return [
        (chain, command)
        for chain, commands in zip(chains, _place_in_groups(reading, described), strict=True)
        for command in commands
        if command.words
    ]


def _runs_each_on_the_success_of_the_one_before(reading: _Reading) -> bool:
    ends_on_a_joint = not reading.pipelines[-1][0].words
    between = reading.joints[:-1] if ends_on_a_joint else reading.joints
    in_background = ends_on_a_joint and reading.joints[-1:] == [BACKGROUND]
    substitutes = any(stage.substitutions for stages in reading.pipelines for stage in stages)
    return not in_background and not substitutes and all(joint == AND for joint in between)


def _only_places(command: ShellCommand) -> bool:
    return command.words[0] in PLACING_WORDS and command.written_to is None


def split_shell_call(text: str, variables: dict[str, str]) -> ShellCall | None:
    try:
        reading = _read_pipelines(_list_tokens(text))
        commands = _describe_commands(reading, dict(variables))
    except ValueError:
        return None
    kept = [(chain, command) for chain, command in commands if not _only_places(command)] or commands
    return ShellCall(
        commands=tuple(command for _, command in kept),
        chained=_runs_each_on_the_success_of_the_one_before(reading),
        chains=tuple(chain for chain, _ in kept),
    )
