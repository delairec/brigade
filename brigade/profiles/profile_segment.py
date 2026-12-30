import dataclasses
from dataclasses import dataclass

from brigade.ledger.run_profiled import FamilyProfile, FirstContext, RunProfiled
from brigade.profiles.act_places import ActPlaces
from brigade.profiles.classified_act import ClassifiedAct
from brigade.profiles.classify_act import classify_act
from brigade.profiles.measure_times import SegmentTimes, measure_times
from brigade.profiles.read_checks import read_checks
from brigade.profiles.spread_cost import CostSpread, spread_cost
from brigade.system.recorded_acts_answer import RecordedActsAnswer

WHOLE_READING = "whole"
CUT_READING = "cut"
NOTHING_READ = "nothing"
OVERSIZED = "oversized"


@dataclass(frozen=True)
class SegmentReading:
    run: str
    segment: int
    finished_at: str
    record: RecordedActsAnswer | None
    cost_usd: float | None
    places: ActPlaces


def _classify_acts(record: RecordedActsAnswer, places: ActPlaces) -> tuple[ClassifiedAct, ...]:
    oversized = frozenset(act.output_path for act in record.acts if act.result == OVERSIZED)
    aimed = dataclasses.replace(places, oversized_outputs=oversized)
    return tuple(classify_act(act, aimed) for act in record.acts)


def _profile_family(
    shares: dict[int, float], record: RecordedActsAnswer, times: SegmentTimes | None, spread: CostSpread | None
) -> FamilyProfile:
    return FamilyProfile(
        acts=sum(shares.values()),
        result_size=round(sum(record.acts[act].result_size * share for act, share in shares.items())),
        tool_ms=None
        if times is None
        else round(sum(times.tool_ms_by_act.get(act, 0) * share for act, share in shares.items())),
        cost_usd=None if spread is None else sum(spread.by_act[act] * share for act, share in shares.items()),
    )


def _share_the_acts(acts: tuple[ClassifiedAct, ...]) -> dict[str, dict[int, float]]:
    shares: dict[str, dict[int, float]] = {}
    for position, classified in enumerate(acts):
        for family in classified.families:
            of_family = shares.setdefault(family, {})
            of_family[position] = of_family.get(position, 0.0) + 1 / len(classified.families)
    return shares


def _describe_first_context(record: RecordedActsAnswer, spread: CostSpread | None) -> FirstContext | None:
    usage = record.turns[0].usage
    if usage is None or usage.cache_creation_input_tokens is None:
        return None
    return FirstContext(
        tokens=usage.cache_creation_input_tokens, cost_usd=None if spread is None else spread.first_context
    )


def profile_segment(reading: SegmentReading) -> RunProfiled:
    record = reading.record
    if record is None or not record.turns:
        return RunProfiled(
            run=reading.run,
            segment=reading.segment,
            reading=NOTHING_READ,
            families={},
            checks=(),
            finished_at=reading.finished_at,
        )
    acts = _classify_acts(record, reading.places)
    times = measure_times(record)
    spread = spread_cost(record, reading.cost_usd)
    return RunProfiled(
        run=reading.run,
        segment=reading.segment,
        reading=CUT_READING if record.cut else WHOLE_READING,
        families={
            family: _profile_family(shares, record, times, spread) for family, shares in _share_the_acts(acts).items()
        },
        checks=read_checks(acts, times),
        finished_at=reading.finished_at,
        model_ms=None if times is None else times.model_ms,
        tool_ms=None if times is None else times.tool_ms,
        idle_ms=None if times is None else times.idle_ms,
        first_context=_describe_first_context(record, spread),
    )
