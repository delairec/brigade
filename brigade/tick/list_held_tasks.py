from brigade.tick.build_snapshot import Snapshot
from brigade.tick.plan_launches import HeldTask, plan_launches
from brigade.tick.read_planned_halts import read_planned_halts


def list_held_tasks(snapshot: Snapshot, actions: tuple) -> tuple[HeldTask, ...]:
    return plan_launches(snapshot, read_planned_halts(snapshot, actions)).held
