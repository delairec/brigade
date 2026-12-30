from dataclasses import dataclass
from typing import ClassVar

DOCUMENT_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class RecordedActsRequest:
    operation: ClassVar[str] = "recorded-acts"
    output: str

    @classmethod
    def from_document(cls, document: dict) -> "RecordedActsRequest":
        return cls(output=document["output"])

    def to_document(self) -> dict:
        return {"schema_version": DOCUMENT_SCHEMA_VERSION, "output": self.output}
