import json
import shlex
import sys

from brigade.errors import BrigadeError
from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.read_inbox import NEW_STATUS, read_inbox
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.format_instant import format_instant
from brigade.ledger.tick_woken import TickWoken
from brigade.runtime import Runtime
from brigade.system.describe_registered_tool import describe_registered_tool
from brigade.system.find_tool_candidates import find_tool_candidates
from brigade.system.list_registered_tools import list_registered_tools
from brigade.system.paths import Paths
from brigade.system.registered_tool import RegisteredTool
from brigade.system.write_json_atomically import write_json_atomically
from brigade.system.write_registered_tool import write_registered_tool
from brigade.tick.gone_tool import GoneTool
from brigade.tick.wake_tick import BY_TOOL, wake_tick

DOCUMENT_SCHEMA_VERSION = 1
GONE_KIND = "tool_gone"
REPLACED_KIND = "tool_replaced"
EVIDENCE_KEY = "registered_tool"
NO_PROJECT = None
NOT_REPLACED = None
NO_COMMAND = None
ADDITION = "brigade tool add"
QUESTION_SEPARATOR = " · "


def _log(line: str) -> None:
    sys.stderr.write(f"brigade tick: {line}\n")


def _list_tools(paths: Paths) -> tuple[RegisteredTool, ...]:
    try:
        return list_registered_tools(paths)
    except BrigadeError:
        return ()


def _read_gone_tools(paths: Paths) -> tuple[GoneTool, ...]:
    if not paths.gone_tools_file.exists():
        return ()
    document = json.loads(paths.gone_tools_file.read_text(encoding="utf-8"))
    return tuple(GoneTool.from_document(tool) for tool in document["tools"])


def _write_addition(name: str, path: str) -> str:
    return f"{ADDITION} {shlex.join((name, path))}"


def _signal_gone(runtime: Runtime, gone: GoneTool) -> None:
    candidates = [{"path": path, "command": _write_addition(gone.name, path)} for path in gone.candidates]
    evidence = {
        "name": gone.name,
        "path": gone.path,
        "replaced_by": NOT_REPLACED,
        "command": f"{ADDITION} {shlex.quote(gone.name)} <path>",
        "candidates": candidates,
    }
    record_signal(
        runtime.paths,
        runtime.now,
        NewSignal(kind=GONE_KIND, project=NO_PROJECT, fingerprint=gone.fingerprint, evidence={EVIDENCE_KEY: evidence}),
    )
    if candidates:
        commands = QUESTION_SEPARATOR.join(candidate["command"] for candidate in candidates)
        _log(f"{gone.name} is gone from {gone.path}, which one replaces it? {commands}")


def _signal_replacement(runtime: Runtime, tool: RegisteredTool, installed: str) -> None:
    evidence = {
        "name": tool.name,
        "path": tool.path,
        "replaced_by": installed,
        "command": NO_COMMAND,
        "candidates": [],
    }
    record_signal(
        runtime.paths,
        runtime.now,
        NewSignal(
            kind=REPLACED_KIND,
            project=NO_PROJECT,
            fingerprint=f"{REPLACED_KIND}:{tool.name}:{format_instant(runtime.now)}",
            evidence={EVIDENCE_KEY: evidence},
        ),
    )
    _log(f"{tool.name} is gone from {tool.path}: registered at {installed}")


def _is_replaced(runtime: Runtime, tool: RegisteredTool, candidates: tuple[str, ...]) -> bool:
    if len(candidates) != 1:
        return False
    try:
        write_registered_tool(runtime.paths, tool.name, candidates[0])
    except BrigadeError:
        return False
    _signal_replacement(runtime, tool, candidates[0])
    return True


def _settle_gone_tool(runtime: Runtime, tool: RegisteredTool, known: dict[str, GoneTool]) -> GoneTool | None:
    candidates = find_tool_candidates(tool.path)
    if _is_replaced(runtime, tool, candidates):
        return None
    earlier = known.get(tool.name)
    since = earlier.since if earlier is not None and earlier.path == tool.path else format_instant(runtime.now)
    gone = GoneTool(name=tool.name, path=tool.path, since=since, candidates=candidates)
    if gone != earlier:
        _signal_gone(runtime, gone)
    return gone


def _dismiss_what_is_settled(runtime: Runtime, settled: set[str]) -> None:
    for signal in read_inbox(runtime.paths.state_root, runtime.now):
        if signal.fingerprint in settled and signal.status == NEW_STATUS:
            dismiss_signal(runtime.paths, runtime.now, signal)


def settle_registered_tools(runtime: Runtime) -> None:
    paths = runtime.paths
    known = _read_gone_tools(paths)
    known_by_name = {tool.name: tool for tool in known}
    settled = [_settle_gone_tool(runtime, tool, known_by_name) for tool in _list_tools(paths) if not tool.found]
    gone = tuple(tool for tool in settled if tool is not None)
    _dismiss_what_is_settled(runtime, {tool.fingerprint for tool in known} - {tool.fingerprint for tool in gone})
    if gone != known:
        document = {"schema_version": DOCUMENT_SCHEMA_VERSION, "tools": [tool.to_document() for tool in gone]}
        write_json_atomically(paths.gone_tools_file, document)
        names = sorted({tool.name for tool in (*known, *gone)})
        wake_tick(paths, runtime.now, TickWoken(cause=BY_TOOL, detail=" ".join(names)))
    for tool in _list_tools(paths):
        _log(describe_registered_tool(tool, paths.machine_search_path))
