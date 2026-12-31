from dataclasses import dataclass

from brigade.system.registered_tool import RegisteredTool


@dataclass(frozen=True)
class CommandResult:
    command: str
    exit_code: int


@dataclass(frozen=True)
class CommitChecks:
    project: str
    commit: str
    results: tuple[CommandResult, ...]
    tools: tuple[RegisteredTool, ...] = ()
