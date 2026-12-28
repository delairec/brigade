from dataclasses import asdict, dataclass, field

DOCUMENT_SCHEMA_VERSION = 1
SLEEP_LOCK_FILE = "sleep.lock"


@dataclass(frozen=True)
class Awaited:
    act: str
    project: str | None = None
    pull_request: int | None = None


@dataclass(frozen=True)
class Sleep:
    since: str
    count: int
    reason: str
    awaits: tuple[Awaited, ...] = ()

    @classmethod
    def from_document(cls, document: dict) -> "Sleep":
        return cls(**{**document, "awaits": tuple(Awaited(**awaited) for awaited in document["awaits"])})


@dataclass(frozen=True)
class DueInstant:
    what: str
    at: str


@dataclass(frozen=True)
class WatchFailure:
    error: str
    since: str


@dataclass(frozen=True)
class SleepRecord:
    sleep: Sleep | None = None
    ticks_with_nothing_left: int = 0
    ticks_at_rest: int = 0
    sleeps_at_next_rest: bool = False
    woken_at: str | None = None
    last_watch: str | None = None
    last_full_tick: str | None = None
    commands_run: int = 0
    configuration_digest: str | None = None
    refs: dict[str, dict[str, str | None]] = field(default_factory=dict)
    due_instants: tuple[DueInstant, ...] = ()
    holds: tuple[str, ...] = ()
    watch_failures: dict[str, WatchFailure] = field(default_factory=dict)

    @classmethod
    def from_document(cls, document: dict) -> "SleepRecord":
        fields = {name: value for name, value in document.items() if name != "schema_version"}
        failures = {project: WatchFailure(**failure) for project, failure in document["watch_failures"].items()}
        return cls(
            **{
                **fields,
                "sleep": None if document["sleep"] is None else Sleep.from_document(document["sleep"]),
                "due_instants": tuple(DueInstant(**due) for due in document["due_instants"]),
                "holds": tuple(document["holds"]),
                "watch_failures": failures,
            }
        )

    def to_document(self) -> dict:
        return {"schema_version": DOCUMENT_SCHEMA_VERSION, **asdict(self)}
