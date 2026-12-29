from brigade.tick.build_snapshot import Snapshot


def list_followed_branches(snapshot: Snapshot, project: str) -> tuple[str, ...]:
    waves = [wave for wave in snapshot.waves if wave.project == project]
    milestones = {milestone.branch for milestone in snapshot.milestones if milestone.project == project}
    bases = {wave.base for wave in waves if wave.base is not None}
    tasks = {task.branch for wave in waves for task in wave.tasks}
    return tuple(sorted(milestones | bases | tasks))
