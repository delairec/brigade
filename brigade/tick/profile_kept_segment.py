from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.ledger.append_event import append_event
from brigade.ledger.run_profiled import RunProfiled
from brigade.runs.describe_profile import ProfiledSegment, describe_profile
from brigade.runs.read_run_document import read_run_document
from brigade.runs.run_locations import RESULT_FILE, RUN_RECORD_FILE, RUNS_DIRECTORY, SEGMENTS_DIRECTORY
from brigade.runtime import Runtime
from brigade.system.parse_configuration import Configuration
from brigade.system.validate_document import Field
from brigade.tick.actions import ProfileKeptSegment

TEXT = Field(kinds=(str,))
RESULT_SHAPE = {"ts": TEXT, "client": TEXT, "cost_usd": Field(kinds=(int, float), nullable=True, optional=True)}
RUN_SHAPE = {"worktree": TEXT}
NOTHING_READ = "nothing"


@dataclass(frozen=True)
class BoundClients:
    configuration: Configuration
    resolve_client: Callable[[str], object]


def _read_segment(run_directory: Path, segment: int) -> ProfiledSegment:
    result_file = run_directory / SEGMENTS_DIRECTORY / str(segment) / RESULT_FILE
    result = read_run_document(result_file, "segment result", RESULT_SHAPE)
    run = read_run_document(run_directory / RUN_RECORD_FILE, "run record", RUN_SHAPE)
    return ProfiledSegment(
        run_directory=run_directory,
        segment=segment,
        finished_at=datetime.fromisoformat(result["ts"]),
        client=result["client"],
        worktree=run["worktree"],
        cost_usd=result.get("cost_usd"),
    )


def _describe_kept_profile(runtime: Runtime, clients: BoundClients, action: ProfileKeptSegment) -> RunProfiled:
    try:
        segment = _read_segment(runtime.paths.state_root / RUNS_DIRECTORY / action.run, action.segment)
        client_adapter = clients.resolve_client(segment.client)
    except (BrigadeError, FileNotFoundError, ValueError):
        return RunProfiled(run=action.run, segment=action.segment, reading=NOTHING_READ, families={}, checks=())
    return describe_profile(segment, client_adapter, clients.configuration, runtime)


def profile_kept_segment(runtime: Runtime, clients: BoundClients, action: ProfileKeptSegment) -> None:
    append_event(runtime.paths, runtime.now, _describe_kept_profile(runtime, clients, action))
