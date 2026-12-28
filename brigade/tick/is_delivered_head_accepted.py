from brigade.tick.build_snapshot import TaskFacts, WaveFacts

VERIFIED_STATE = "verified"
PASSING_VERDICT = "pass"


def is_delivered_head_accepted(wave: WaveFacts, task: TaskFacts) -> bool:
    return (
        wave.states.get(task.name) == VERIFIED_STATE
        and task.delivered_head == task.preflighted_head
        and task.verdict is not None
        and task.verdict.verdict == PASSING_VERDICT
        and task.verdict.head == task.delivered_head
    )
