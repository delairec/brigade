from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.read_ledger import read_ledger as read_the_ledger
from brigade.runtime import Runtime
from brigade.system.paths import Paths
from brigade.system.poll_until_signalled import poll_until_signalled as poll_until_really_signalled
from brigade.system.trail_writer import TrailWriter
from brigade.tick.read_live_blockers import read_live_blockers as read_the_live_blockers
from tests.unit.create_test_paths import create_test_paths
from tests.unit.keep_stderr_as_is import keep_stderr_as_is
from tests.unit.refuse_to_run import refuse_to_run

FIXED_NOW = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
UNWRITTEN_PATHS = create_test_paths(Path("/nonexistent"))


def _refuse_to_spawn(request):
    raise AssertionError(f"{' '.join(request.argv)} should not be spawned")


def _refuse_to_start_piped(request):
    raise AssertionError(f"{' '.join(request.argv)} should not be started")


def _refuse_to_signal(pid: int, sent: int):
    raise AssertionError(f"the process {pid} should not be signalled")


def _refuse_to_resolve(kind: str, name: str, *arguments):
    raise AssertionError(f"the {kind} plugin {name} should not be resolved")


def _keep_no_trace(trace) -> None:
    pass


def _read_no_worktree_state(worktree: Path, progress_file: Path) -> None:
    return None


def _read_no_branch(run_process, reading) -> dict[str, str]:
    return {}


def _answer_from_no_terminal(question: str) -> None:
    return None


def create_test_runtime(
    paths: Paths = UNWRITTEN_PATHS,
    run_process=refuse_to_run,
    spawn_process=_refuse_to_spawn,
    start_piped_process=_refuse_to_start_piped,
    signal_process=_refuse_to_signal,
    resolve_plugin=_refuse_to_resolve,
    now: datetime = FIXED_NOW,
    trail: TrailWriter | None = None,
    poll_until_signalled=poll_until_really_signalled,
    read_ledger=read_the_ledger,
    read_live_blockers=read_the_live_blockers,
    ask_on_terminal=_answer_from_no_terminal,
    read_worktree_state=_read_no_worktree_state,
    read_branch_commits=_read_no_branch,
) -> Runtime:
    return Runtime(
        run_process=run_process,
        spawn_process=spawn_process,
        start_piped_process=start_piped_process,
        signal_process=signal_process,
        paths=paths,
        now=now,
        read_clock=lambda: now,
        read_monotonic=lambda: 0.0,
        entry_point=Path("/srv/brigade/bin/brigade"),
        trail=TrailWriter(_keep_no_trace, keep_stderr_as_is) if trail is None else trail,
        resolve_plugin=resolve_plugin,
        poll_until_signalled=poll_until_signalled,
        read_ledger=read_ledger,
        read_live_blockers=read_live_blockers,
        ask_on_terminal=ask_on_terminal,
        read_worktree_state=read_worktree_state,
        read_branch_commits=read_branch_commits,
    )
