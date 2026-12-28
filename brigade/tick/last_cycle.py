from dataclasses import dataclass

from brigade.tick.build_snapshot import Snapshot
from brigade.tick.head_proof import HoldingHead


@dataclass(frozen=True)
class HeldAction:
    action: object
    held_by: HoldingHead


@dataclass(frozen=True)
class LastCycle:
    snapshot: Snapshot
    actions: tuple = ()
    held: tuple[HeldAction, ...] = ()
