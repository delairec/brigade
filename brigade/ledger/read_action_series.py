import dataclasses

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.is_same_error import is_same_error
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.ledger.tick_action_passed import TickActionPassed
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.ledger.tick_action_unplanned import TickActionUnplanned
from brigade.ledger.wave_started import WaveStarted

ENDINGS = (TickActionPassed, TickActionUnplanned)
NOT_COUNTED = None


def _count_failure(counted: ActionSeries | None, entry: LedgerEntry, project: str | None) -> ActionSeries:
    error = entry.event.error
    if counted is None or not is_same_error(counted.error, error):
        return ActionSeries(
            acted=entry.event.acted, project=project, error=error, failures=1, first=entry.instant, last=entry.instant
        )
    return dataclasses.replace(
        counted, error=error, failures=counted.failures + 1, last=entry.instant, retry_requested=False
    )


def read_action_series(entries: tuple[LedgerEntry, ...]) -> dict[TickAction, ActionSeries]:
    projects_of_waves: dict[str, str] = {}
    series: dict[TickAction, ActionSeries] = {}
    for entry in entries:
        event = entry.event
        if isinstance(event, WaveStarted):
            projects_of_waves[event.wave] = event.project
        elif isinstance(event, TickActionFailed) and event.names_its_object:
            project = event.project or projects_of_waves.get(event.wave)
            series[event.acted] = _count_failure(series.get(event.acted), entry, project)
        elif isinstance(event, ENDINGS):
            series.pop(event.acted, NOT_COUNTED)
        elif isinstance(event, TickActionRetryRequested) and event.acted in series:
            series[event.acted] = dataclasses.replace(series[event.acted], retry_requested=True)
    return series
