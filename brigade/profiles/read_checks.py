import shlex
from dataclasses import dataclass

from brigade.ledger.run_profiled import CheckProfile
from brigade.profiles.act_families import GATE, LINT, TEST
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.follow_head import UNKNOWN_HEAD, follow_head
from brigade.profiles.measure_times import SegmentTimes
from brigade.profiles.read_verdicts import Verdict, read_verdicts
from brigade.profiles.shell_call import ShellCommand

CHECK_KINDS = (TEST, LINT, GATE)
WHOLE = "whole"
BACKGROUND = "background"
READ_SHAPE = "read"
WHOLE_READER = "cat"
GREEN_OUTCOME = "pass"
RED_OUTCOME = "red"
NOT_READABLE = "not_readable"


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


def _find_verdict(verdicts: tuple[Verdict, ...]) -> Verdict | None:
    return next((verdict for verdict in verdicts if not verdict.passed), next(iter(verdicts), None))


def _read_own_verdict(check: _LaunchedCheck) -> Verdict | None:
    launcher = check.launcher
    verdicts = read_verdicts(check.kind, launcher.act.output)
    rank = launcher.families[: check.position].count(check.kind)
    launched = launcher.families.count(check.kind)
    if launched == 1 and verdicts:
        return _find_verdict(verdicts)
    if len(verdicts) == launched:
        return verdicts[rank]
    if not launcher.call.chained:
        return None
    if not launcher.act.failed:
        return Verdict(passed=True)
    return Verdict(passed=False) if len(launcher.call.commands) == 1 else None


def _prints_whole(command: ShellCommand, path: str) -> bool:
    reads_it = command.words[0] == WHOLE_READER and path in command.words
    return reads_it and not command.filtered and command.written_to is None


def _reads_whole(classified: ClassifiedAct, commands: tuple[ShellCommand, ...], path: str) -> bool:
    if classified.act.result != WHOLE:
        return False
    reads_the_file = classified.act.shape == READ_SHAPE and classified.act.target == path
    return reads_the_file or any(_prints_whole(command, path) for command in commands)


def _read_later_verdict(check: _LaunchedCheck, path: str) -> Verdict | None:
    launcher = check.launcher
    later = check.acts[check.act_position + 1 :]
    readings = [(launcher, launcher.call.commands[check.position + 1 :]), *((act, act.call.commands) for act in later)]
    verdicts = (
        _find_verdict(read_verdicts(check.kind, classified.act.output))
        for classified, commands in readings
        if _reads_whole(classified, commands, path)
    )
    return next((verdict for verdict in verdicts if verdict is not None), None)


def _read_verdict(check: _LaunchedCheck) -> Verdict | None:
    act = check.launcher.act
    command = check.command
    if command.filtered:
        return None
    if command.written_to is not None:
        return _read_later_verdict(check, command.written_to)
    if act.output_path is not None:
        return _read_later_verdict(check, act.output_path)
    return _read_own_verdict(check) if act.result == WHOLE else None


def _measure_duration(check: _LaunchedCheck, times: SegmentTimes | None) -> int | None:
    alone = len(check.launcher.call.commands) == 1
    if times is None or not alone or check.launcher.act.result == BACKGROUND:
        return None
    return times.tool_ms_by_act.get(check.act_position)


def _describe_check(check: _LaunchedCheck, commit: str | None, times: SegmentTimes | None) -> CheckProfile:
    verdict = _read_verdict(check)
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


def read_checks(acts: tuple[ClassifiedAct, ...], times: SegmentTimes | None) -> tuple[CheckProfile, ...]:
    head = UNKNOWN_HEAD
    checks = []
    for act_position, classified in enumerate(acts):
        for position, command in enumerate(classified.call.commands):
            head = follow_head(head, command, classified.act.output)
            check = _LaunchedCheck(acts=acts, act_position=act_position, position=position)
            if check.kind in CHECK_KINDS:
                checks.append(_describe_check(check, head, times))
    return tuple(checks)
