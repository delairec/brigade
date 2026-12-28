from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class TickWoken:
    name: ClassVar[str] = "tick.woken"
    cause: str
    detail: str | None

    @classmethod
    def from_document(cls, document: dict) -> "TickWoken":
        return cls(cause=document["cause"], detail=document["detail"])

    def to_document(self) -> dict:
        return {"cause": self.cause, "detail": self.detail}
