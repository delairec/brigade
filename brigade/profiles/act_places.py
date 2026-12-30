from dataclasses import dataclass


@dataclass(frozen=True)
class ActPlaces:
    worktree: str
    run_directory: str
    temporary_directory: str
    oversized_outputs: frozenset[str] = frozenset()
