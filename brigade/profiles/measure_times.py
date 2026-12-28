from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from brigade.system.recorded_acts_answer import RecordedActsAnswer

NO_ACT = None


@dataclass(frozen=True)
class SegmentTimes:
    model_ms: int
    tool_ms: int
    idle_ms: int
    tool_ms_by_act: dict[int, int]


@dataclass(frozen=True)
class _Moment:
    instant: datetime
    act: int | None = NO_ACT
    ends_a_turn: bool = False


def _list_moments(record: RecordedActsAnswer) -> list[_Moment]:
    starts = [] if record.started_at is None else [_Moment(datetime.fromisoformat(record.started_at))]
    messages = [
        _Moment(datetime.fromisoformat(instant), ends_a_turn=turn.finished and rank == len(turn.message_instants))
        for turn in record.turns
        for rank, instant in enumerate(turn.message_instants, start=1)
    ]
    results = [
        _Moment(datetime.fromisoformat(act.answered_at), act=position)
        for position, act in enumerate(record.acts)
        if act.answered_at is not None
    ]
    return sorted([*starts, *messages, *results], key=lambda moment: moment.instant)


def measure_times(record: RecordedActsAnswer) -> SegmentTimes | None:
    moments = _list_moments(record)
    if not moments:
        return None
    model_ms = 0
    idle_ms = 0
    tool_ms_by_act = {}
    for previous, moment in pairwise(moments):
        gap_ms = round((moment.instant - previous.instant).total_seconds() * 1000)
        if previous.ends_a_turn:
            idle_ms += gap_ms
        elif moment.act is NO_ACT:
            model_ms += gap_ms
        else:
            tool_ms_by_act[moment.act] = gap_ms
    return SegmentTimes(
        model_ms=model_ms, tool_ms=sum(tool_ms_by_act.values()), idle_ms=idle_ms, tool_ms_by_act=tool_ms_by_act
    )
