import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.ledger.format_instant import format_instant
from brigade.ledger.run_profiled import RunProfiled
from brigade.profiles.act_places import ActPlaces
from brigade.profiles.profile_segment import SegmentReading, profile_segment
from brigade.runs.run_locations import SEGMENTS_DIRECTORY, STDOUT_FILE
from brigade.runtime import Runtime
from brigade.system.ask_named_client import ask_named_client
from brigade.system.client_question import ClientQuestion
from brigade.system.parse_configuration import Configuration
from brigade.system.recorded_acts_answer import RecordedActsAnswer
from brigade.system.recorded_acts_request import RecordedActsRequest

NOTHING_RECORDED = None


@dataclass(frozen=True)
class ProfiledSegment:
    run_directory: Path
    segment: int
    finished_at: datetime
    client: str
    worktree: str
    cost_usd: float | None


def _describe_reading(segment: ProfiledSegment, record: RecordedActsAnswer | None) -> SegmentReading:
    return SegmentReading(
        run=segment.run_directory.name,
        segment=segment.segment,
        finished_at=format_instant(segment.finished_at),
        record=record,
        cost_usd=segment.cost_usd,
        places=ActPlaces(
            worktree=segment.worktree,
            run_directory=str(segment.run_directory),
            temporary_directory=tempfile.gettempdir(),
        ),
    )


def describe_profile(
    segment: ProfiledSegment, client_adapter: object, configuration: Configuration, runtime: Runtime
) -> RunProfiled:
    output = segment.run_directory / SEGMENTS_DIRECTORY / str(segment.segment) / STDOUT_FILE
    try:
        request = RecordedActsRequest(output=output.read_text(encoding="utf-8", errors="replace"))
        record = ask_named_client(client_adapter, ClientQuestion(segment.client, request), configuration, runtime)
        return profile_segment(_describe_reading(segment, record))
    except (BrigadeError, FileNotFoundError, ValueError):
        return profile_segment(_describe_reading(segment, NOTHING_RECORDED))
