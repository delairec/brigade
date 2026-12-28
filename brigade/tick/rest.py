from dataclasses import dataclass

from brigade.tick.sleep_record import Awaited

KEPT_AWAKE = "kept_awake"
NOTHING_LEFT = "nothing_left"
USER_ALONE = "user_alone"


@dataclass(frozen=True)
class Rest:
    state: str
    awaits: tuple[Awaited, ...] = ()
    holds: tuple[str, ...] = ()
