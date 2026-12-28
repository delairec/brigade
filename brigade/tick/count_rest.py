import dataclasses
from datetime import datetime

from brigade.ledger.format_instant import format_instant
from brigade.tick.rest import KEPT_AWAKE, NOTHING_LEFT, Rest
from brigade.tick.sleep_record import Sleep, SleepRecord

TICKS_WITH_NOTHING_LEFT_BEFORE_SLEEP = 3
TICKS_AT_REST_BEFORE_SLEEP = 12


def count_rest(record: SleepRecord, rest: Rest, now: datetime) -> SleepRecord:
    if rest.state == KEPT_AWAKE:
        return dataclasses.replace(record, ticks_with_nothing_left=0, ticks_at_rest=0)
    nothing_left = record.ticks_with_nothing_left + 1 if rest.state == NOTHING_LEFT else 0
    at_rest = record.ticks_at_rest + 1
    counted = dataclasses.replace(record, ticks_with_nothing_left=nothing_left, ticks_at_rest=at_rest)
    is_nothing_left_for_long = nothing_left >= TICKS_WITH_NOTHING_LEFT_BEFORE_SLEEP
    if not (is_nothing_left_for_long or at_rest >= TICKS_AT_REST_BEFORE_SLEEP or record.sleeps_at_next_rest):
        return counted
    sleep = Sleep(
        since=format_instant(now),
        count=nothing_left if is_nothing_left_for_long else at_rest,
        reason=rest.state,
        awaits=rest.awaits,
    )
    return dataclasses.replace(counted, sleep=sleep, sleeps_at_next_rest=False)
