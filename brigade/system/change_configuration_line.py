import json
import re
import tomllib
from dataclasses import dataclass

from brigade.errors import BrigadeError

BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
STRING_VALUE = r"""(?:"(?:[^"\\]|\\.)*"|'[^']*')"""
TABLE_HEADER = re.compile(r"\s*\[")
LINE_END = "\n"
CARRIAGE_RETURN_LINE_END = "\r\n"


@dataclass(frozen=True)
class ConfigurationLine:
    table: str
    key: str
    value: str | None


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _render_line(line: ConfigurationLine, line_end: str) -> str:
    key = line.key if BARE_KEY.fullmatch(line.key) else _quote(line.key)
    return f"{key} = {_quote(line.value)}{line_end}"


def _locate_section(lines: list[str], table: str) -> range | None:
    header = re.compile(rf"\s*\[\s*{re.escape(table)}\s*\]\s*(#.*)?\n?")
    opening = next((index for index, text in enumerate(lines) if header.fullmatch(text)), None)
    if opening is None:
        return None
    closing = (index for index in range(opening + 1, len(lines)) if TABLE_HEADER.match(lines[index]))
    return range(opening + 1, next(closing, len(lines)))


def _change_value(text: str, line: ConfigurationLine) -> str | None:
    keys = "|".join(re.escape(written) for written in (line.key, _quote(line.key), f"'{line.key}'"))
    written = re.fullmatch(rf"(\s*(?:{keys})\s*=\s*){STRING_VALUE}(.*)", text, re.DOTALL)
    if written is None:
        return None
    before, after = written.groups()
    return "" if line.value is None else f"{before}{_quote(line.value)}{after}"


def _end_the_last_line(lines: list[str], line_end: str) -> list[str]:
    if not lines or lines[-1].endswith(LINE_END):
        return lines
    return [*lines[:-1], f"{lines[-1]}{line_end}"]


def _change_lines(content: str, line: ConfigurationLine) -> str:
    line_end = CARRIAGE_RETURN_LINE_END if CARRIAGE_RETURN_LINE_END in content else LINE_END
    lines = re.findall(r"[^\n]*\n|[^\n]+", content)
    section = _locate_section(lines, line.table)
    for index in section or ():
        changed = _change_value(lines[index], line)
        if changed is not None:
            return "".join([*lines[:index], changed, *lines[index + 1 :]])
    if line.value is None:
        return content
    added = _render_line(line, line_end)
    ended = _end_the_last_line(lines, line_end)
    if section is None:
        return "".join([*ended, line_end, f"[{line.table}]{line_end}", added])
    return "".join([*ended[: section.start], added, *ended[section.start :]])


def _describe_expected(content: str, line: ConfigurationLine) -> dict:
    document = tomllib.loads(content)
    table = {key: value for key, value in document.get(line.table, {}).items() if key != line.key}
    changed = table if line.value is None else {**table, line.key: line.value}
    return {**document, line.table: changed}


def _reads_as(content: str, expected: dict) -> bool:
    try:
        return tomllib.loads(content) == expected
    except tomllib.TOMLDecodeError:
        return False


def change_configuration_line(content: str, line: ConfigurationLine) -> str:
    changed = _change_lines(content, line)
    if not _reads_as(changed, _describe_expected(content, line)):
        raise BrigadeError(f"{line.table}.{line.key} cannot be changed on a line of its own: change it by hand")
    return changed
