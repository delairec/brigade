from dataclasses import dataclass


@dataclass(frozen=True)
class PlanToMerge:
    project: str
    merge_command: str
