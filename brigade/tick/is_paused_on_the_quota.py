from brigade.tick.build_snapshot import TaskFacts, WaveFacts

QUOTA_REASON = "quota"
BLOCKED_ON_QUOTA_STATE = "blocked:quota"


def is_paused_on_the_quota(wave: WaveFacts, task: TaskFacts) -> bool:
    is_wave_blocked_on_the_quota = wave.pause is not None and wave.pause.reason == QUOTA_REASON
    return is_wave_blocked_on_the_quota or wave.states.get(task.name) == BLOCKED_ON_QUOTA_STATE
