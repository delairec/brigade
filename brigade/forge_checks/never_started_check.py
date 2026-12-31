from dataclasses import dataclass


@dataclass(frozen=True)
class NeverStartedCheck:
    project: str
    check: str
    place: str
