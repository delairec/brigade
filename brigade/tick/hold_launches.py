import dataclasses

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.format_instant import format_instant
from brigade.ledger.tick_action import TickAction
from brigade.tick.actions import LaunchOrder, LaunchStudy
from brigade.tick.build_snapshot import Snapshot, TaskFacts, WaveFacts
from brigade.tick.decide_launch import decide_launch
from brigade.tick.identify_action import identify_action


def _describe_launch_hold(series: ActionSeries) -> str:
    return (
        f"its launch failed {series.failures} times in a row,"
        f" brigade tries again at {format_instant(series.next_retry)}"
    )


def _hold_launch(wave: WaveFacts, task: TaskFacts, on_hold: dict[TickAction, ActionSeries]) -> TaskFacts:
    series = on_hold.get(identify_action(decide_launch(wave, task)))
    return task if series is None else dataclasses.replace(task, launch_hold=_describe_launch_hold(series))


def hold_launches(snapshot: Snapshot, on_hold: tuple[ActionSeries, ...]) -> Snapshot:
    series_by_action = {series.acted: series for series in on_hold}
    waves = tuple(
        dataclasses.replace(wave, tasks=tuple(_hold_launch(wave, task, series_by_action) for task in wave.tasks))
        for wave in snapshot.waves
    )
    studies = tuple(
        dataclasses.replace(study, launch_on_hold=identify_action(LaunchStudy(study=study.name)) in series_by_action)
        for study in snapshot.studies
    )
    orders = tuple(
        dataclasses.replace(order, launch_on_hold=identify_action(LaunchOrder(order=order.name)) in series_by_action)
        for order in snapshot.orders
    )
    return dataclasses.replace(snapshot, waves=waves, studies=studies, orders=orders)
