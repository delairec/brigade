from dataclasses import dataclass

from brigade.profiles.shell_call import ShellCall
from brigade.system.recorded_acts_answer import RecordedAct


@dataclass(frozen=True)
class ClassifiedAct:
    act: RecordedAct
    families: tuple[str, ...]
    call: ShellCall
