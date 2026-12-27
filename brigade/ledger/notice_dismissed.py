from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class NoticeDismissed:
    name: ClassVar[str] = "notice.dismissed"
    notice: str

    @classmethod
    def from_document(cls, document: dict) -> "NoticeDismissed":
        return cls(notice=document["notice"])

    def to_document(self) -> dict:
        return {"notice": self.notice}
