from dataclasses import asdict, dataclass, fields


@dataclass(frozen=True)
class TickAction:
    action: str
    project: str | None = None
    wave: str | None = None
    task: str | None = None
    milestone: str | None = None
    branch: str | None = None
    order: str | None = None
    study: str | None = None
    worktree: str | None = None
    run: str | None = None
    segment: int | None = None

    @classmethod
    def from_document(cls, document: dict) -> "TickAction":
        return cls(**{field.name: document.get(field.name) for field in fields(TickAction)})

    @property
    def acted(self) -> "TickAction":
        return TickAction(**{field.name: getattr(self, field.name) for field in fields(TickAction)})

    def to_document(self) -> dict:
        return asdict(self)
