from dataclasses import dataclass


@dataclass(frozen=True)
class GoneTool:
    name: str
    path: str
    since: str
    candidates: tuple[str, ...]

    @property
    def fingerprint(self) -> str:
        return f"tool_gone:{self.name}:{self.since}"

    @classmethod
    def from_document(cls, document: dict) -> "GoneTool":
        return cls(
            name=document["name"],
            path=document["path"],
            since=document["since"],
            candidates=tuple(document["candidates"]),
        )

    def to_document(self) -> dict:
        return {"name": self.name, "path": self.path, "since": self.since, "candidates": list(self.candidates)}
