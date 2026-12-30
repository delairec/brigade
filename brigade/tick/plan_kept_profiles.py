from collections.abc import Callable
from pathlib import Path

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.run_profiled import RunProfiled
from brigade.runs.run_locations import RESULT_FILE, SEGMENTS_DIRECTORY
from brigade.tick.actions import ProfileKeptSegment

FINISHED_SEGMENTS = f"*/{SEGMENTS_DIRECTORY}/*/{RESULT_FILE}"


def plan_kept_profiles(
    runs_directory: Path, read_entries: Callable[[], tuple[LedgerEntry, ...]]
) -> tuple[ProfileKeptSegment, ...]:
    finished = {(result.parents[2].name, int(result.parent.name)) for result in runs_directory.glob(FINISHED_SEGMENTS)}
    profiled = {
        (entry.event.run, entry.event.segment) for entry in read_entries() if isinstance(entry.event, RunProfiled)
    }
    return tuple(ProfileKeptSegment(run=run, segment=segment) for run, segment in sorted(finished - profiled))
