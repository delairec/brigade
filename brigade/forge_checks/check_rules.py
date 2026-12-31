from dataclasses import dataclass


@dataclass(frozen=True)
class CheckRules:
    required: tuple[str, ...]
    counts_every_run: bool
