from dataclasses import dataclass

from brigade.system.recorded_acts_answer import RecordedActsAnswer, RecordedTurn, TokenWeights

FIRST_TURN = 0


@dataclass(frozen=True)
class CostSpread:
    first_context: float
    by_act: tuple[float, ...]


def _weigh_the_turn(turn: RecordedTurn, weights: TokenWeights) -> float:
    if turn.usage is None:
        return 0.0
    return (
        turn.usage.input_tokens * weights.input_tokens
        + turn.usage.output_tokens * weights.output_tokens
        + turn.usage.cache_read_input_tokens * weights.cache_read_input_tokens
    )


def _weigh_what_it_adds(turn: RecordedTurn, weights: TokenWeights) -> float:
    if turn.usage is None:
        return 0.0
    return (turn.usage.cache_creation_input_tokens or 0) * weights.cache_creation_input_tokens


class _Ledger:
    def __init__(self, record: RecordedActsAnswer):
        self._acts = record.acts
        self.by_act = [0.0] * len(record.acts)
        self.first_context = 0.0

    def charge_evenly(self, positions: list[int], weight: float) -> None:
        for position in positions:
            self.by_act[position] += weight / len(positions)

    def charge_by_result(self, positions: list[int], weight: float) -> None:
        brought = sum(self._acts[position].result_size for position in positions)
        if brought == 0:
            self.charge_evenly(positions, weight)
            return
        for position in positions:
            self.by_act[position] += weight * self._acts[position].result_size / brought


def _charge_the_turns(record: RecordedActsAnswer, weights: TokenWeights) -> _Ledger:
    ledger = _Ledger(record)
    awaiting_an_act = 0.0
    last_acts = []
    for number, turn in enumerate(record.turns):
        added = _weigh_what_it_adds(turn, weights)
        if number == FIRST_TURN:
            ledger.first_context += added
        elif last_acts:
            ledger.charge_by_result(last_acts, added)
        else:
            awaiting_an_act += added
        awaiting_an_act += _weigh_the_turn(turn, weights)
        issued = [position for position, act in enumerate(record.acts) if act.turn == number]
        if issued:
            ledger.charge_evenly(issued, awaiting_an_act)
            awaiting_an_act = 0.0
            last_acts = issued
    if last_acts:
        ledger.charge_evenly(last_acts, awaiting_an_act)
    else:
        ledger.first_context += awaiting_an_act
    return ledger


def spread_cost(record: RecordedActsAnswer, cost_usd: float | None) -> CostSpread | None:
    if cost_usd is None or record.token_weights is None:
        return None
    charged = _charge_the_turns(record, record.token_weights)
    total = charged.first_context + sum(charged.by_act)
    if total == 0:
        return None
    return CostSpread(
        first_context=charged.first_context * cost_usd / total,
        by_act=tuple(weight * cost_usd / total for weight in charged.by_act),
    )
