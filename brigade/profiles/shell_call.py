from dataclasses import dataclass


@dataclass(frozen=True)
class ShellCommand:
    words: tuple[str, ...]
    written_to: str | None = None
    group_written_to: str | None = None
    filtered: bool = False

    @property
    def printed_to(self) -> str | None:
        return self.group_written_to if self.written_to is None else self.written_to


@dataclass(frozen=True)
class ShellCall:
    commands: tuple[ShellCommand, ...]
    chained: bool
    chains: tuple[int, ...]
