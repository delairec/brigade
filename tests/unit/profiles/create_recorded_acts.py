from brigade.system.recorded_acts_answer import RecordedAct, RecordedActsAnswer, RecordedTurn, TokenWeights, TurnUsage

WEIGHTS = TokenWeights(input_tokens=1, output_tokens=5, cache_creation_input_tokens=2, cache_read_input_tokens=0.1)
NOTHING_WRITTEN_TO_THE_CACHE = 0


def create_shell_act(command: str, output: str = "", **changes) -> RecordedAct:
    return create_act("shell", command=command, output=output, **changes)


def create_act(shape: str, **changes) -> RecordedAct:
    recorded = {
        "turn": 0,
        "command": None,
        "target": None,
        "issued_at": None,
        "answered_at": None,
        "result": "whole",
        "result_size": 0,
        "output": "",
        "output_path": None,
        "failed": False,
    }
    return RecordedAct(shape=shape, **{**recorded, **changes})


def create_turn(*message_instants: str, finished: bool = False, usage: TurnUsage | None = None) -> RecordedTurn:
    return RecordedTurn(message_instants=message_instants, finished=finished, usage=usage)


def create_usage(
    output_tokens: int, cache_creation: int | None = NOTHING_WRITTEN_TO_THE_CACHE, cache_read: int = 0
) -> TurnUsage:
    return TurnUsage(
        input_tokens=0,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_creation,
        cache_read_input_tokens=cache_read,
    )


def create_record(turns: tuple, acts: tuple, **changes) -> RecordedActsAnswer:
    recorded = {"cut": False, "started_at": None, "token_weights": WEIGHTS}
    return RecordedActsAnswer(turns=turns, acts=acts, **{**recorded, **changes})
