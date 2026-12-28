from dataclasses import asdict, dataclass

DOCUMENT_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class TokenWeights:
    input_tokens: float
    output_tokens: float
    cache_creation_input_tokens: float
    cache_read_input_tokens: float


@dataclass(frozen=True)
class TurnUsage:
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int | None
    cache_read_input_tokens: int


@dataclass(frozen=True)
class RecordedTurn:
    message_instants: tuple[str, ...]
    finished: bool
    usage: TurnUsage | None

    @classmethod
    def from_document(cls, document: dict) -> "RecordedTurn":
        usage = document["usage"]
        return cls(
            message_instants=tuple(document["message_instants"]),
            finished=document["finished"],
            usage=None if usage is None else TurnUsage(**usage),
        )


@dataclass(frozen=True)
class RecordedAct:
    turn: int
    shape: str
    command: str | None
    target: str | None
    issued_at: str | None
    answered_at: str | None
    result: str
    result_size: int
    output: str
    output_path: str | None
    failed: bool


@dataclass(frozen=True)
class RecordedActsAnswer:
    cut: bool
    started_at: str | None
    token_weights: TokenWeights | None
    turns: tuple[RecordedTurn, ...]
    acts: tuple[RecordedAct, ...]

    @classmethod
    def from_document(cls, document: dict) -> "RecordedActsAnswer":
        weights = document["token_weights"]
        return cls(
            cut=document["cut"],
            started_at=document["started_at"],
            token_weights=None if weights is None else TokenWeights(**weights),
            turns=tuple(RecordedTurn.from_document(turn) for turn in document["turns"]),
            acts=tuple(RecordedAct(**act) for act in document["acts"]),
        )

    def to_document(self) -> dict:
        return {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "cut": self.cut,
            "started_at": self.started_at,
            "token_weights": None if self.token_weights is None else asdict(self.token_weights),
            "turns": [{**asdict(turn), "message_instants": list(turn.message_instants)} for turn in self.turns],
            "acts": [asdict(act) for act in self.acts],
        }
