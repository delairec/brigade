import shlex
from dataclasses import dataclass
from itertools import takewhile

from brigade.ledger.run_profiled import CheckProfile
from brigade.profiles.act_families import CHECK_KINDS
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.follow_head import UNKNOWN_HEAD, follow_head
from brigade.profiles.measure_times import SegmentTimes
from brigade.profiles.read_launched_verdicts import PrintedCall, read_launched_verdicts
from brigade.profiles.read_verdicts import Verdict
from brigade.profiles.shell_call import ShellCommand

WHOLE = "whole"
BACKGROUND = "background"
READ_SHAPE = "read"
WHOLE_READER = "cat"
GREEN_OUTCOME = "pass"
RED_OUTCOME = "red"
NOT_READABLE = "not_readable"
NEVER_LAUNCHED = ()


@dataclass(frozen=True)
class _LaunchedCheck:
    acts: tuple[ClassifiedAct, ...]
    act_position: int
    position: int

    @property
    def launcher(self) -> ClassifiedAct:
        return self.acts[self.act_position]

    @property
    def command(self) -> ShellCommand:
        return self.launcher.call.commands[self.position]

    @property
    def kind(self) -> str:
        return self.launcher.families[self.position]


def _prints_whole(command: ShellCommand, path: str) -> bool:
    reads_it = command.words[0] == WHOLE_READER and path in command.words
    return reads_it and not command.filtered and command.printed_to is None


def _reads_whole(classified: ClassifiedAct, commands: tuple[ShellCommand, ...], path: str) -> bool:
    if classified.act.result != WHOLE:
        return False
    reads_the_file = classified.act.shape == READ_SHAPE and classified.act.target == path
    return reads_the_file or any(_prints_whole(command, path) for command in commands)


def _writes(classified: ClassifiedAct, path: str) -> bool:
    return any(command.printed_to == path for command in classified.call.commands)


def _list_later_readers(check: _LaunchedCheck, path: str) -> list[ClassifiedAct]:
    launcher = check.launcher
    later = takewhile(lambda act: not _writes(act, path), check.acts[check.act_position + 1 :])
    readings = [(launcher, launcher.call.commands[check.position + 1 :]), *((act, act.call.commands) for act in later)]
    return [classified for classified, commands in readings if _reads_whole(classified, commands, path)]


def _list_outputs_of_the_call(check: _LaunchedCheck) -> list[str]:
    act = check.launcher.act
    if act.output_path is not None:
        return [reader.act.output for reader in _list_later_readers(check, act.output_path)]
    return [act.output] if act.result == WHOLE else []


def _read_file(check: _LaunchedCheck, path: str) -> list[dict[int, Verdict | None]]:
    return [
        read_launched_verdicts(
            PrintedCall(
                launcher=check.launcher,
                output=reader.act.output,
                failed=None,
                file=path,
                holds_the_file_alone=reader is not check.launcher,
            )
        )
        for reader in _list_later_readers(check, path)
    ]


def _read_calls(check: _LaunchedCheck) -> list[dict[int, Verdict | None]]:
    act = check.launcher.act
    failed = None if act.result == BACKGROUND else act.failed
    return [
        read_launched_verdicts(PrintedCall(launcher=check.launcher, output=output, failed=failed))
        for output in _list_outputs_of_the_call(check)
    ]


def _read_verdict(check: _LaunchedCheck, readings: list[dict[int, Verdict | None]]) -> Verdict | None:
    if check.command.filtered:
        return None
    verdicts = [reading[check.position] for reading in readings]
    return next((verdict for verdict in verdicts if verdict is not None), None)


def _measure_duration(check: _LaunchedCheck, times: SegmentTimes | None) -> int | None:
    alone = len(check.launcher.call.commands) == 1
    if times is None or not alone or check.launcher.act.result == BACKGROUND:
        return None
    return times.tool_ms_by_act.get(check.act_position)


def _describe_launched_check(
    check: _LaunchedCheck, verdict: Verdict | None, commit: str | None, times: SegmentTimes | None
) -> CheckProfile:
    duration_ms = _measure_duration(check, times)
    if verdict is None:
        return CheckProfile(kind=check.kind, outcome=NOT_READABLE, commit=commit, duration_ms=duration_ms)
    if verdict.passed:
        return CheckProfile(kind=check.kind, outcome=GREEN_OUTCOME, commit=commit, duration_ms=duration_ms)
    return CheckProfile(
        kind=check.kind,
        outcome=RED_OUTCOME,
        commit=commit,
        duration_ms=duration_ms,
        failed_command=verdict.failed_command or shlex.join(check.command.words),
    )


def _describe_check(check: _LaunchedCheck, commit: str | None, times: SegmentTimes | None) -> tuple[CheckProfile, ...]:
    calls = _read_calls(check)
    file = check.command.printed_to
    readings = calls if file is None else _read_file(check, file)
    if any(check.position not in reading for reading in (*calls, *readings)):
        return NEVER_LAUNCHED
    return (_describe_launched_check(check, _read_verdict(check, readings), commit, times),)


def read_checks(acts: tuple[ClassifiedAct, ...], times: SegmentTimes | None) -> tuple[CheckProfile, ...]:
    head = UNKNOWN_HEAD
    checks = []
    for act_position, classified in enumerate(acts):
        for position, command in enumerate(classified.call.commands):
            head = follow_head(head, command, classified.act.output)
            check = _LaunchedCheck(acts=acts, act_position=act_position, position=position)
            if check.kind in CHECK_KINDS:
                checks.extend(_describe_check(check, head, times))
    return tuple(checks)
