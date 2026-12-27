from dataclasses import dataclass
from typing import ClassVar

BY_TICK = {"by_tick": True}
BY_HAND_OR_UNSAID = {}


@dataclass(frozen=True)
class WaveResumed:
    name: ClassVar[str] = "wave.resumed"
    wave: str
    reason: str
    by_tick: bool = False

    @classmethod
    def from_document(cls, document: dict) -> "WaveResumed":
        return cls(wave=document["wave"], reason=document["reason"], by_tick=document.get("by_tick", False))

    def to_document(self) -> dict:
        return {"wave": self.wave, "reason": self.reason, **(BY_TICK if self.by_tick else BY_HAND_OR_UNSAID)}
