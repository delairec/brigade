from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class TickWatchFailed:
    name: ClassVar[str] = "tick.watch_failed"
    project: str
    error: str

    @classmethod
    def from_document(cls, document: dict) -> "TickWatchFailed":
        return cls(project=document["project"], error=document["error"])

    def to_document(self) -> dict:
        return {"project": self.project, "error": self.error}
