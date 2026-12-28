import re
from dataclasses import dataclass

from brigade.profiles.act_families import GATE, LINT, TEST

RED = "red"
PASSED = "passed"
FAILED_RESULT = "fail"
GATE_LINE = re.compile(r"^(ok|pass|fail)  (.+?)  [\d.]+ s$", re.MULTILINE)
VERDICT_LINES = {
    TEST: re.compile(
        r"^(?:(?P<red>FAILED \(|=+ .*\b\d+ (?:failed|error))|(?P<passed>OK(?: \(.*\))?$|=+ .*\b\d+ passed))",
        re.MULTILINE,
    ),
    LINT: re.compile(
        r"(?P<red>^Found \d+ error|\d+ files? would be reformatted|\b[1-9]\d* error\(s\))"
        r"|(?P<passed>^All checks passed!|^\d+ files? already formatted)",
        re.MULTILINE,
    ),
}


@dataclass(frozen=True)
class Verdict:
    passed: bool
    failed_command: str | None = None


def _read_gate(output: str) -> tuple[Verdict, ...]:
    lines = GATE_LINE.findall(output)
    failed = [command for result, command in lines if result == FAILED_RESULT]
    if failed:
        return (Verdict(passed=False, failed_command=failed[0]),)
    return (Verdict(passed=True),) if lines else ()


def read_verdicts(kind: str, output: str) -> tuple[Verdict, ...]:
    if kind == GATE:
        return _read_gate(output)
    return tuple(Verdict(passed=match[PASSED] is not None) for match in VERDICT_LINES[kind].finditer(output))
