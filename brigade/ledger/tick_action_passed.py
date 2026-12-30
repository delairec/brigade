from dataclasses import asdict, dataclass
from typing import ClassVar

from brigade.ledger.tick_action import TickAction


@dataclass(frozen=True, kw_only=True)
class TickActionPassed(TickAction):
    name: ClassVar[str] = "tick.action_passed"
    failures: int

    @classmethod
    def from_document(cls, document: dict) -> "TickActionPassed":
        return cls(**asdict(TickAction.from_document(document)), failures=document["failures"])
