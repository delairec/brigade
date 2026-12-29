from datetime import datetime

from brigade.ledger.append_event import append_event
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.system.paths import Paths

LAUNCH_OF_S3 = TickAction(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main")


def create_failure(acted: TickAction = LAUNCH_OF_S3, error: str = "fatal: already exists") -> TickActionFailed:
    return TickActionFailed(**acted.to_document(), error=error, names_its_object=True)


def fail_launch(paths: Paths, *instants: datetime) -> None:
    for instant in instants:
        append_event(paths, instant, create_failure())
