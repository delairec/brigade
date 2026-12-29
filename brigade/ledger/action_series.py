from dataclasses import dataclass
from datetime import datetime, timedelta

from brigade.ledger.tick_action import TickAction

FAILURES_BEFORE_HOLD = 3
RETRY_DELAY = timedelta(hours=1)


@dataclass(frozen=True)
class ActionSeries:
    acted: TickAction
    project: str | None
    error: str
    failures: int
    first: datetime
    last: datetime
    retry_requested: bool = False

    @property
    def is_on_hold(self) -> bool:
        return self.failures >= FAILURES_BEFORE_HOLD

    @property
    def next_retry(self) -> datetime:
        return self.last + RETRY_DELAY

    def holds_back(self, now: datetime) -> bool:
        return self.is_on_hold and not self.retry_requested and self.last <= now < self.next_retry
