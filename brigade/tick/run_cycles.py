from collections.abc import Callable
from dataclasses import dataclass, replace

from brigade.tick.apply_actions import AppliedActions
from brigade.tick.build_snapshot import Snapshot
from brigade.tick.last_cycle import LastCycle
from brigade.tick.plan_launches import HeldTask


@dataclass(frozen=True)
class Cycles:
    build_snapshot: Callable[[], Snapshot]
    decide: Callable[[Snapshot], tuple]
    apply: Callable[[tuple], AppliedActions]
    cap: int


@dataclass(frozen=True)
class CyclesOutcome:
    actions_applied: int
    actions_failed: int
    merge_commands: tuple[str, ...] = ()
    held_tasks: tuple[HeldTask, ...] = ()
    last_cycle: LastCycle | None = None


def run_cycles(cycles: Cycles) -> CyclesOutcome:
    actions_applied = 0
    failed = ()
    for _ in range(cycles.cap):
        snapshot = cycles.build_snapshot()
        actions = tuple(action for action in cycles.decide(snapshot) if action not in failed)
        last_cycle = LastCycle(snapshot=snapshot, actions=actions)
        if not actions:
            break
        applied = cycles.apply(actions)
        actions_applied += applied.applied
        failed += applied.failed
        last_cycle = replace(last_cycle, held=applied.held)
    return CyclesOutcome(actions_applied=actions_applied, actions_failed=len(failed), last_cycle=last_cycle)
