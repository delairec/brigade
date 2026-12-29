import re
from dataclasses import dataclass

from brigade.profiles.act_families import LINT, TEST


@dataclass(frozen=True)
class VerdictPrinter:
    kind: str
    programs: tuple[str, ...]
    lines: re.Pattern[str]
    prints_when_passing: bool


def _create_printer(kind: str, programs: tuple[str, ...], red: str, passed: str | None = None) -> VerdictPrinter:
    lines = f"(?P<red>{red})" if passed is None else f"(?P<red>{red})|(?P<passed>{passed})"
    return VerdictPrinter(
        kind=kind,
        programs=programs,
        lines=re.compile(lines, re.MULTILINE),
        prints_when_passing=passed is not None,
    )


VERDICT_PRINTERS = (
    _create_printer(
        TEST,
        ("unittest", "pytest", "coverage run"),
        red=r"^(?:FAILED \(|=+ .*\b\d+ (?:failed|error))",
        passed=r"^(?:OK(?: \(.*\))?$|=+ .*\b\d+ passed)",
    ),
    _create_printer(TEST, ("coverage",), red=r"^Coverage failure: "),
    _create_printer(
        LINT,
        ("ruff check",),
        red=r"^Found \d+ errors?\b(?! in | \(\d+ fixed, 0 remaining\))",
        passed=r"^(?:All checks passed!|Found \d+ errors? \(\d+ fixed, 0 remaining\))",
    ),
    _create_printer(
        LINT,
        ("ruff format",),
        red=r"\d+ files? would be reformatted",
        passed=r"^\d+ files? already formatted",
    ),
    _create_printer(LINT, ("mypy", "tsc"), red=r"^Found \d+ errors? in "),
    _create_printer(LINT, ("awawa lint",), red=r"\b[1-9]\d* error\(s\)"),
    _create_printer(LINT, ("awawa fmt",), red=r"^would reformat "),
)
