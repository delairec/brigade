import re
from dataclasses import dataclass

from brigade.profiles.act_families import GATE
from brigade.profiles.verdict_printers import VERDICT_PRINTERS, VerdictPrinter

RED = "red"
FAILED_RESULT = "fail"
GATE_LINE = re.compile(r"^(ok|pass|fail)  (.+?)  [\d.]+ s$", re.MULTILINE)


@dataclass(frozen=True)
class Verdict:
    passed: bool
    failed_command: str | None = None
    printer: VerdictPrinter | None = None


def _read_gate(output: str) -> tuple[Verdict, ...]:
    lines = GATE_LINE.findall(output)
    failed = [command for result, command in lines if result == FAILED_RESULT]
    if failed:
        return (Verdict(passed=False, failed_command=failed[0]),)
    return (Verdict(passed=True),) if lines else ()


def read_verdicts(kind: str, output: str) -> tuple[Verdict, ...]:
    if kind == GATE:
        return _read_gate(output)
    printed = [
        (match.start(), Verdict(passed=match[RED] is None, printer=printer))
        for printer in VERDICT_PRINTERS
        if printer.kind == kind
        for match in printer.lines.finditer(output)
    ]
    return tuple(verdict for _, verdict in sorted(printed, key=lambda line: line[0]))
