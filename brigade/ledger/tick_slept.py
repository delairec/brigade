from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class TickSlept:
    name: ClassVar[str] = "tick.slept"
    count: int
    reason: str
    awaits: tuple[str, ...]

    @classmethod
    def from_document(cls, document: dict) -> "TickSlept":
        return cls(count=document["count"], reason=document["reason"], awaits=tuple(document["awaits"]))

    def to_document(self) -> dict:
        return {"count": self.count, "reason": self.reason, "awaits": list(self.awaits)}
