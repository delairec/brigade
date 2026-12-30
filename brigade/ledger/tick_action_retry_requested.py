from dataclasses import asdict, dataclass
from typing import ClassVar

from brigade.ledger.tick_action import TickAction


@dataclass(frozen=True)
class TickActionRetryRequested(TickAction):
    name: ClassVar[str] = "tick.action_retry_requested"

    @classmethod
    def from_document(cls, document: dict) -> "TickActionRetryRequested":
        return cls(**asdict(TickAction.from_document(document)))
