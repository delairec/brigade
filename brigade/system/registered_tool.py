from dataclasses import dataclass


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    path: str
    found: bool

    @classmethod
    def from_document(cls, document: dict) -> "RegisteredTool":
        return cls(name=document["name"], path=document["path"], found=document["found"])

    def to_document(self) -> dict:
        return {"name": self.name, "path": self.path, "found": self.found}
