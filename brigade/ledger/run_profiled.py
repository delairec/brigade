from dataclasses import asdict, dataclass
from typing import ClassVar

OPTIONAL_FIELDS = ("finished_at", "model_ms", "tool_ms", "idle_ms")


def _omit_absent(fields: dict) -> dict:
    return {name: value for name, value in fields.items() if value is not None}


@dataclass(frozen=True)
class FamilyProfile:
    acts: float
    result_size: int
    tool_ms: int | None = None
    cost_usd: float | None = None


@dataclass(frozen=True)
class FirstContext:
    tokens: int
    cost_usd: float | None = None


@dataclass(frozen=True)
class CheckProfile:
    kind: str
    outcome: str
    commit: str | None = None
    duration_ms: int | None = None
    failed_command: str | None = None


@dataclass(frozen=True)
class RunProfiled:
    name: ClassVar[str] = "run.profiled"
    run: str
    segment: int
    reading: str
    families: dict[str, FamilyProfile]
    checks: tuple[CheckProfile, ...]
    finished_at: str | None = None
    model_ms: int | None = None
    tool_ms: int | None = None
    idle_ms: int | None = None
    first_context: FirstContext | None = None

    @classmethod
    def from_document(cls, document: dict) -> "RunProfiled":
        first_context = document.get("first_context")
        return cls(
            run=document["run"],
            segment=document["segment"],
            reading=document["reading"],
            families={family: FamilyProfile(**measured) for family, measured in document["families"].items()},
            checks=tuple(CheckProfile(**check) for check in document["checks"]),
            **{name: document.get(name) for name in OPTIONAL_FIELDS},
            first_context=None if first_context is None else FirstContext(**first_context),
        )

    def to_document(self) -> dict:
        first_context = None if self.first_context is None else _omit_absent(asdict(self.first_context))
        return {
            "run": self.run,
            "segment": self.segment,
            "reading": self.reading,
            "families": {family: _omit_absent(asdict(measured)) for family, measured in self.families.items()},
            "checks": [_omit_absent(asdict(check)) for check in self.checks],
            **_omit_absent({name: getattr(self, name) for name in OPTIONAL_FIELDS}),
            **_omit_absent({"first_context": first_context}),
        }
