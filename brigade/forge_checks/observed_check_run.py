from dataclasses import dataclass


@dataclass(frozen=True)
class ObservedCheckRun:
    repository: str
    pull_request: int | None
    branch: str
    base: str | None
    head: str
    name: str
    conclusion: str
    completed_at: str | None
