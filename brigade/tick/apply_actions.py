from collections.abc import Callable, Mapping
from dataclasses import dataclass

from brigade.errors import BrigadeError
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.tick.head_proof import HoldingHead
from brigade.tick.last_cycle import HeldAction

NAMED_NOWHERE = None


@dataclass(frozen=True)
class AppliedActions:
    applied: int
    failed: tuple
    held: tuple[HeldAction, ...] = ()


def _describe_failure(action: object, error: BrigadeError) -> TickActionFailed:
    return TickActionFailed(
        action=type(action).__name__,
        project=getattr(action, "project", NAMED_NOWHERE),
        wave=getattr(action, "wave", NAMED_NOWHERE),
        task=getattr(action, "task", NAMED_NOWHERE),
        error=str(error),
    )


def apply_actions(
    actions: tuple,
    executors: Mapping[type, Callable[[object], HoldingHead | None]],
    record_failure: Callable[[TickActionFailed], None],
) -> AppliedActions:
    failed = []
    held = []
    for action in actions:
        execute = executors.get(type(action))
        if execute is None:
            raise BrigadeError(f"the tick has no executor for the action {type(action).__name__}")
        try:
            held_by = execute(action)
        except BrigadeError as error:
            record_failure(_describe_failure(action, error))
            failed.append(action)
        else:
            if held_by is not None:
                held.append(HeldAction(action=action, held_by=held_by))
    return AppliedActions(applied=len(actions) - len(failed), failed=tuple(failed), held=tuple(held))
