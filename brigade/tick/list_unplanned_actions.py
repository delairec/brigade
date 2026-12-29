from dataclasses import dataclass

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.tick_action import TickAction
from brigade.runtime import Runtime


@dataclass(frozen=True)
class TickPlan:
    planned: frozenset[TickAction]
    projects_read: frozenset[str]


def list_unplanned_actions(runtime: Runtime, plan: TickPlan) -> tuple[ActionSeries, ...]:
    series = read_action_series(runtime.read_ledger(runtime.paths.state_root).entries)
    return tuple(
        counted
        for acted, counted in series.items()
        if acted not in plan.planned and (counted.project is None or counted.project in plan.projects_read)
    )
