from dataclasses import dataclass


@dataclass(frozen=True)
class ShellCommand:
    words: tuple[str, ...]
    written_to: str | None = None
    filtered: bool = False


@dataclass(frozen=True)
class ShellCall:
    commands: tuple[ShellCommand, ...]
    chained: bool
    chains: tuple[int, ...]
