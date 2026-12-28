import re
from pathlib import PurePosixPath

WRAPPERS = ("timeout", "env", "command", "uvx", "uv", "npx", "rtk", "xargs")
RUN_WORDS = ("run", "proxy")
VALUED_OPTIONS = ("--from", "-C", "-c", "-R")
DURATION = re.compile(r"[\d.]+[smh]?")
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=.*")
PYTHON = re.compile(r"python[\d.]*")
PYTHON_NAME = "python"
MODULE_OPTION = "-m"
VERSION_MARK = "@"


def _name_word(word: str) -> str:
    name = PurePosixPath(word).name.partition(VERSION_MARK)[0]
    return PYTHON_NAME if PYTHON.fullmatch(name) else name


def _drop_options(words: tuple[str, ...]) -> tuple[str, ...]:
    kept = []
    remaining = iter(words)
    for word in remaining:
        if word in VALUED_OPTIONS:
            next(remaining, None)
        elif not word.startswith("-"):
            kept.append(word)
    return tuple(kept)


def _belongs_to_the_wrapper(word: str) -> bool:
    return word in RUN_WORDS or DURATION.fullmatch(word) is not None or ASSIGNMENT.fullmatch(word) is not None


def _unwrap(words: tuple[str, ...]) -> tuple[str, ...]:
    position = 1
    while position < len(words) and (words[position].startswith("-") or _belongs_to_the_wrapper(words[position])):
        position += 2 if words[position] in VALUED_OPTIONS else 1
    return words[position:]


def name_program(words: tuple[str, ...]) -> tuple[str, ...]:
    program = _name_word(words[0])
    if program == PYTHON_NAME and words[1:2] == (MODULE_OPTION,) and len(words) > len((program, MODULE_OPTION)):
        return name_program(words[2:])
    wrapped = _unwrap(words) if program in WRAPPERS else ()
    if wrapped:
        return name_program(wrapped)
    return (program, *_drop_options(words[1:]))
