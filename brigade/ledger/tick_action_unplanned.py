from dataclasses import asdict, dataclass
from typing import ClassVar

from brigade.ledger.tick_action import TickAction


@dataclass(frozen=True, kw_only=True)
class TickActionUnplanned(TickAction):
    name: ClassVar[str] = "tick.action_unplanned"
    failures: int

    @classmethod
    def from_document(cls, document: dict) -> "TickActionUnplanned":
        return cls(**asdict(TickAction.from_document(document)), failures=document["failures"])
