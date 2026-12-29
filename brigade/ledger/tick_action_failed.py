from dataclasses import asdict, dataclass
from typing import ClassVar

from brigade.ledger.tick_action import TickAction

NAMED_SINCE_ITS_OBJECT_IS = "milestone"


@dataclass(frozen=True, kw_only=True)
class TickActionFailed(TickAction):
    name: ClassVar[str] = "tick.action_failed"
    error: str
    names_its_object: bool = False

    @classmethod
    def from_document(cls, document: dict) -> "TickActionFailed":
        return cls(
            **asdict(TickAction.from_document(document)),
            error=document["error"],
            names_its_object=NAMED_SINCE_ITS_OBJECT_IS in document,
        )

    def to_document(self) -> dict:
        if self.names_its_object:
            return {**self.acted.to_document(), "error": self.error}
        return {
            "action": self.action,
            "project": self.project,
            "wave": self.wave,
            "task": self.task,
            "error": self.error,
        }
