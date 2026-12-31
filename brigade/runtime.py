import functools
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.git.read_branch_commits import RemoteReading, read_branch_commits
from brigade.git.read_worktree_state import WorktreeState, read_worktree_state
from brigade.ledger.read_ledger import LedgerReading, read_ledger
from brigade.mining.read_text_scrubber import read_text_scrubber
from brigade.system.ask_on_terminal import ask_on_terminal
from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.paths import Paths, build_paths
from brigade.system.poll_until_signalled import poll_until_signalled
from brigade.system.process_trace import ProcessTrace
from brigade.system.read_registered_tools import read_registered_tools
from brigade.system.render_trace import render_trace
from brigade.system.resolve_plugin import PluginSources, resolve_plugin
from brigade.system.run_process import ProcessRecord, ProcessRequest, run_process
from brigade.system.spawn_process import SpawnRequest, spawn_process
from brigade.system.start_piped_process import PipedProcess, PipedProcessRequest, start_piped_process
from brigade.system.stderr_masker import StderrMasker
from brigade.system.trail_writer import TrailWriter
from brigade.tick.read_live_blockers import read_live_blockers


@dataclass(frozen=True)
class Invocation:
    command: str
    verbose: bool


@dataclass(frozen=True)
class Runtime:
    run_process: Callable[[ProcessRequest], ProcessRecord]
    spawn_process: Callable[[SpawnRequest], object]
    start_piped_process: Callable[[PipedProcessRequest], PipedProcess]
    signal_process: Callable[[int, int], None]
    paths: Paths
    now: datetime
    read_clock: Callable[[], datetime]
    read_monotonic: Callable[[], float]
    entry_point: Path
    trail: TrailWriter
    resolve_plugin: Callable[..., object]
    poll_until_signalled: Callable[[Callable[[], bool], float], bool]
    read_ledger: Callable[[Path], LedgerReading]
    read_live_blockers: Callable[[Callable[[ProcessRequest], ProcessRecord], Path, str], tuple[str, ...]]
    ask_on_terminal: Callable[[str], str | None]
    read_worktree_state: Callable[[Path, Path], WorktreeState | None]
    read_branch_commits: Callable[[Callable[[ProcessRequest], ProcessRecord], RemoteReading], dict[str, str]]


def _report_nothing(trace: ProcessTrace) -> None:
    pass


def _choose_report(invocation: Invocation) -> Callable[[ProcessTrace], None]:
    if not invocation.verbose:
        return _report_nothing
    return lambda trace: sys.stderr.write(f"brigade {invocation.command}: {render_trace(trace)}\n")


def _equip_worktree_state_reading(environment: Mapping[str, str]) -> Callable[[Path, Path], WorktreeState | None]:
    run_untraced_process = functools.partial(run_process, record_trace=_report_nothing, environment=environment)
    return functools.partial(read_worktree_state, run_untraced_process)


def _link_tools(paths: Paths) -> None:
    try:
        tools = read_registered_tools(paths.configuration_file)
    except BrigadeError:
        return
    link_registered_tools(paths, tools)


def build_runtime(invocation: Invocation, inherited: Mapping[str, str]) -> Runtime:
    paths = build_paths(inherited)
    environment = {**inherited, "PATH": paths.executable_search_path}
    _link_tools(paths)

    def read_scrubber() -> Callable[[str], str]:
        return read_text_scrubber(run_recorded_process, paths.config_root)

    trail = TrailWriter(_choose_report(invocation), StderrMasker(read_scrubber).mask)
    run_recorded_process = functools.partial(run_process, record_trace=trail.append, environment=environment)
    sources = PluginSources(executable_search_path=paths.executable_search_path, run_process=run_recorded_process)
    return Runtime(
        run_process=run_recorded_process,
        spawn_process=functools.partial(spawn_process, record_trace=trail.append, environment=environment),
        start_piped_process=functools.partial(start_piped_process, environment=environment),
        signal_process=os.kill,
        paths=paths,
        now=datetime.now(UTC),
        read_clock=functools.partial(datetime.now, UTC),
        read_monotonic=time.monotonic,
        entry_point=Path(sys.argv[0]).absolute(),
        trail=trail,
        resolve_plugin=functools.partial(resolve_plugin, sources=sources),
        poll_until_signalled=poll_until_signalled,
        read_ledger=read_ledger,
        read_live_blockers=read_live_blockers,
        ask_on_terminal=functools.partial(ask_on_terminal, sys.stdin, sys.stderr),
        read_worktree_state=_equip_worktree_state_reading(environment),
        read_branch_commits=read_branch_commits,
    )
