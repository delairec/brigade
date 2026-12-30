from collections.abc import Iterable
from dataclasses import dataclass

from brigade.tick.build_snapshot import ProjectFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.decide_launch import decide_launch
from brigade.tick.find_launch_hold import LaunchRound, find_launch_holds
from brigade.waves.read_task_state import PARKED_STATE
from brigade.waves.read_wave_pause import WavePause

BUILD_SLOT = "build"
WAITING_STATE = "queued"
RUNNING_STATE = "running"
STARTING_STATES = (WAITING_STATE, PARKED_STATE)


@dataclass(frozen=True)
class HeldTask:
    project: str
    wave: str
    task: str
    cause: str

    @classmethod
    def from_document(cls, document: dict) -> "HeldTask":
        return cls(project=document["project"], wave=document["wave"], task=document["task"], cause=document["cause"])

    def to_document(self) -> dict:
        return {"project": self.project, "wave": self.wave, "task": self.task, "cause": self.cause}


@dataclass(frozen=True)
class LaunchPlan:
    launches: tuple
    held: tuple[HeldTask, ...]


def _count_used_slots(project: ProjectFacts) -> int:
    return sum(1 for live in project.live_runs if live.slot == BUILD_SLOT)


def _is_starting(task: TaskFacts, wave: WaveFacts) -> bool:
    return wave.states.get(task.name, WAITING_STATE) in STARTING_STATES and task.name not in wave.implemented


def _is_relaunched(task: TaskFacts, wave: WaveFacts, live_tasks: frozenset) -> bool:
    return (
        wave.states.get(task.name) == RUNNING_STATE
        and (task.rebased_by_last_run or task.stopped_by_login)
        and (wave.wave, task.name) not in live_tasks
    )


@dataclass(frozen=True)
class ProjectRound:
    slots: int
    used_slots: int


@dataclass(frozen=True)
class RoundHold:
    wave: WaveFacts
    task: TaskFacts
    hold: str | None


def find_round_holds(
    waves: Iterable[WaveFacts],
    projects: dict[str, ProjectRound],
    halts: dict[str, WavePause],
    live_tasks: frozenset,
) -> tuple[RoundHold, ...]:
    used_slots = {name: project.used_slots for name, project in projects.items()}
    holds = []
    for wave in waves:
        launch_round = LaunchRound(
            halt=halts.get(wave.wave), used_slots=used_slots[wave.project], slots=projects[wave.project].slots
        )
        candidates = (task for task in wave.tasks if _is_starting(task, wave) or _is_relaunched(task, wave, live_tasks))
        for task, hold in find_launch_holds(candidates, wave, launch_round):
            if hold is None:
                used_slots[wave.project] += 1
            holds.append(RoundHold(wave=wave, task=task, hold=hold))
    return tuple(holds)


def plan_launches(snapshot: Snapshot, halts: dict[str, WavePause]) -> LaunchPlan:
    projects = {
        project.name: ProjectRound(slots=project.slots, used_slots=_count_used_slots(project))
        for project in snapshot.projects
    }
    live_tasks = frozenset((live.wave, live.task) for project in snapshot.projects for live in project.live_runs)
    launches = []
    held = []
    for round_hold in find_round_holds(snapshot.waves, projects, halts, live_tasks):
        wave, task = round_hold.wave, round_hold.task
        is_failing = task.launch_hold is not None and round_hold.hold == task.launch_hold
        if round_hold.hold is None or is_failing:
            launches.append(decide_launch(wave, task))
        if is_failing or (round_hold.hold is not None and _is_starting(task, wave)):
            held.append(HeldTask(project=wave.project, wave=wave.wave, task=task.name, cause=round_hold.hold))
    return LaunchPlan(launches=tuple(launches), held=tuple(held))
