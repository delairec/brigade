from dataclasses import dataclass

from brigade.profiles.act_families import CHECK_KINDS
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.find_verdict import find_verdict
from brigade.profiles.find_verdict_printer import find_verdict_printer
from brigade.profiles.read_verdicts import Verdict, read_verdicts

PASSED = Verdict(passed=True)
RED = Verdict(passed=False)
NOT_SHOWN = None
NOTHING_SHOWN = -1


@dataclass(frozen=True)
class PrintedCall:
    launcher: ClassifiedAct
    output: str
    failed: bool | None
    file: str | None = None
    holds_the_file_alone: bool = False


def _prints_there(printed: PrintedCall, position: int) -> bool:
    command = printed.launcher.call.commands[position]
    return not command.filtered and command.printed_to == printed.file


def _list_peers(printed: PrintedCall, kind: str) -> list[int]:
    launcher = printed.launcher
    peers = [peer for peer, family in enumerate(launcher.families) if family == kind]
    if not printed.holds_the_file_alone:
        return peers
    return [peer for peer in peers if launcher.call.commands[peer].printed_to == printed.file]


def _read_at_its_rank(
    launcher: ClassifiedAct, verdicts: tuple[Verdict, ...], peers: list[int], position: int
) -> Verdict | None:
    in_their_order = len({launcher.call.commands[peer].printed_to for peer in peers}) == 1
    return verdicts[peers.index(position)] if in_their_order and len(verdicts) == len(peers) else NOT_SHOWN


def _read_among_peers(printed: PrintedCall, peers: list[int], position: int) -> Verdict | None:
    launcher = printed.launcher
    verdicts = read_verdicts(launcher.families[position], printed.output)
    printers = {peer: find_verdict_printer(launcher.call.commands[peer]) for peer in peers}
    printer = printers[position]
    if printer is None:
        return _read_at_its_rank(launcher, verdicts, peers, position)
    own = tuple(verdict for verdict in verdicts if verdict.printer is printer)
    sharing = [peer for peer in peers if printers[peer] is printer]
    if not printer.prints_when_passing:
        return find_verdict(own) if len(sharing) == 1 else NOT_SHOWN
    if len(own) > len(sharing):
        return _read_at_its_rank(launcher, verdicts, peers, position)
    chained = len({launcher.call.chains[peer] for peer in sharing}) == 1
    each_run_prints = chained and all(_prints_there(printed, peer) for peer in sharing)
    if each_run_prints and sharing.index(position) < len(own):
        return own[sharing.index(position)]
    return _read_at_its_rank(launcher, own, sharing, position)


def _read_shown(printed: PrintedCall, position: int) -> Verdict | None:
    kind = printed.launcher.families[position]
    if kind not in CHECK_KINDS or not _prints_there(printed, position):
        return NOT_SHOWN
    peers = _list_peers(printed, kind)
    if len(peers) == 1:
        return find_verdict(read_verdicts(kind, printed.output))
    return _read_among_peers(printed, peers, position)


def _read_after_the_last_shown(
    printed: PrintedCall, last: Verdict | None, positions: list[int]
) -> dict[int, Verdict | None]:
    call = printed.launcher.call
    if call.chained and printed.failed is False:
        return dict.fromkeys(positions, PASSED)
    if last is not None and not last.passed:
        return {}
    is_the_red_one = call.chained and len(call.commands) == 1 and printed.failed
    return dict.fromkeys(positions, RED if is_the_red_one else NOT_SHOWN)


def _read_chain(printed: PrintedCall, positions: list[int]) -> dict[int, Verdict | None]:
    shown = {position: _read_shown(printed, position) for position in positions}
    last = max((position for position in positions if shown[position] is not None), default=NOTHING_SHOWN)
    launched = {position: shown[position] or PASSED for position in positions if position <= last}
    after = [position for position in positions if position > last]
    return {**launched, **_read_after_the_last_shown(printed, shown.get(last), after)}


def read_launched_verdicts(printed: PrintedCall) -> dict[int, Verdict | None]:
    chains = printed.launcher.call.chains
    launched = {}
    for chain in dict.fromkeys(chains):
        launched.update(_read_chain(printed, [position for position, own in enumerate(chains) if own == chain]))
    return launched
