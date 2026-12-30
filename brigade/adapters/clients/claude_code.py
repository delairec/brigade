import json
import math
import re
import shlex
from pathlib import Path

from brigade.adapters.clients.describe_unreadable_output import describe_unreadable_output
from brigade.adapters.clients.read_claude_code_acts import read_claude_code_acts
from brigade.errors import BrigadeError

SCHEMA_VERSION = 1
CLIENT_NAME = "claude-code"
EXECUTABLE = "claude"
UNATTENDED_OPTIONS = ("--print", "--output-format", "stream-json", "--verbose", "--permission-mode", "dontAsk")
REASONING_DEFAULTS = {
    "deepest": {"model": "fable", "effort": "max"},
    "deep": {"model": "fable", "effort": "high"},
    "standard": {"model": "opus", "effort": "high"},
    "light": {"model": "sonnet", "effort": "medium"},
}
CAPABILITY_TOOLS = {
    "read": ("Read", "Glob", "Grep"),
    "write": ("Edit", "Write", "NotebookEdit"),
    "shell": ("Bash",),
    "net": ("WebFetch", "WebSearch"),
}
WRITE_CAPABILITY = "write"
PROGRESS_FILE_TOOLS = ("Write", "Edit")
TURN_MARGIN_DIVISOR = 4
USAGE_COUNTERS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
MODEL_USAGE_COUNTERS = {
    "input_tokens": "inputTokens",
    "output_tokens": "outputTokens",
    "cache_creation_input_tokens": "cacheCreationInputTokens",
    "cache_read_input_tokens": "cacheReadInputTokens",
}
TASK_NOTIFICATION_ORIGIN = "task-notification"
RATE_LIMIT_PATTERN = re.compile(
    r"limit reached|hit your (?:[\w-]+ )?limit|usage limit|rate limit|out of usage credits", re.IGNORECASE
)
AUTHENTICATION_PATTERN = re.compile(r"Failed to authenticate|auth login")
RESET_PATTERN = re.compile(r"resets (?:at )?(\d{1,2})(?::(\d{2}))?(am|pm)?(?: \(([^)]+)\))?", re.IGNORECASE)
ERROR_SUBTYPE_PREFIX = "error"
TRANSCRIPT_MESSAGE_TYPES = ("user", "assistant")
SUBAGENTS_DIRECTORY = "subagents"
SUBAGENT_TRANSCRIPTS = "*.jsonl"
IDENTIFYING_ARGUMENTS = ("file_path", "command", "pattern", "path", "url", "query")
REFUSAL_PATTERN = re.compile(r"has been denied|haven't granted it")
TRUNCATION_PATTERN = re.compile(r"^<persisted-output>\n.*?Full output saved to: (\S+)", re.DOTALL)
BLOCKED_OUTCOME = "blocked"
END_DECLARATIONS = {f"brigade-end: {outcome}": outcome for outcome in ("done", "handed_over", BLOCKED_OUTCOME)}
UNDECLARED = "undeclared"
HOOK_STOPPED = "hook_stopped"
SOFT_LIMIT = "soft_limit"


def _bind_models(request: dict) -> dict:
    return {
        level: request["reasoning_table"].get(level, default_row)["model"]
        for level, default_row in REASONING_DEFAULTS.items()
    }


def _probe(request: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "client": CLIENT_NAME,
        "version_argv": [EXECUTABLE, "--version"],
        "operations": ["probe", "launch", "result", "resume", "transcripts", "actions", "recorded-acts"],
        "features": ["turn_count", "tool_grants", "reset_hour", "graceful_stop"],
        "models": _bind_models(request),
        "edit_tools": list(CAPABILITY_TOOLS[WRITE_CAPABILITY]),
    }


def _build_role_options(request: dict) -> list[str]:
    role = request["role"]
    reasoning = request["reasoning_table"].get(role["reasoning"], REASONING_DEFAULTS[role["reasoning"]])
    max_turns = role["budget"] + math.ceil(role["budget"] / TURN_MARGIN_DIVISOR)
    tools = [tool for capability in role["capabilities"] for tool in CAPABILITY_TOOLS[capability]]
    progress_rules = [f"{tool}(/{request['progress_file']})" for tool in PROGRESS_FILE_TOOLS]
    return [
        "--model",
        reasoning["model"],
        "--effort",
        reasoning["effort"],
        "--max-turns",
        str(max_turns),
        "--append-system-prompt-file",
        role["package_file"],
        "--allowedTools",
        ",".join([*tools, *progress_rules]),
    ]


def _build_stop_options(stop_hook) -> list[str]:
    if stop_hook is None:
        return []
    hook = {"type": "command", "command": shlex.join(stop_hook)}
    return ["--settings", json.dumps({"hooks": {"PostToolUse": [{"matcher": "*", "hooks": [hook]}]}})]


def _build_command(request: dict, session_options: list[str]) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "argv": [
            EXECUTABLE,
            *UNATTENDED_OPTIONS,
            *session_options,
            *_build_role_options(request),
            *_build_stop_options(request["stop_hook"]),
        ],
        "environment": {},
        "stdin": request["brief"],
        "session_id": request["session_id"],
    }


def _read_event(line: str) -> dict:
    try:
        event = json.loads(line)
    except ValueError:
        return {}
    if not isinstance(event, dict):
        return {}
    return event


def _read_result_events(stdout: str) -> list[dict]:
    events = (_read_event(line) for line in stdout.splitlines())
    return [event for event in events if event.get("type") == "result"]


def _sum_durations(result_events: list[dict]) -> int | None:
    durations = [event["duration_ms"] for event in result_events if event.get("duration_ms") is not None]
    return sum(durations) if durations else None


def _sum_model_usage(model_usage: dict) -> dict:
    return {
        counter: sum(model[name] for model in model_usage.values()) for counter, name in MODEL_USAGE_COUNTERS.items()
    }


def _read_usage(result: dict):
    model_usage = result.get("modelUsage")
    if isinstance(model_usage, dict):
        return _sum_model_usage(model_usage)
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None
    return {counter: usage.get(counter, 0) for counter in USAGE_COUNTERS}


def _format_hour(hour: str, minutes: str, meridiem: str) -> str:
    hour_of_day = int(hour)
    if meridiem is not None:
        hour_of_day = hour_of_day % 12 + (12 if meridiem.lower() == "pm" else 0)
    return f"{hour_of_day:02d}:{minutes or '00'}"


def _read_reset(message: str):
    match = RESET_PATTERN.search(message)
    if match is None:
        return None
    hour, minutes, meridiem, timezone = match.groups()
    return {"hour": _format_hour(hour, minutes, meridiem), "timezone": timezone}


def _names_rate_limit(message) -> bool:
    return message is not None and RATE_LIMIT_PATTERN.search(message) is not None


def _names_authentication_failure(message) -> bool:
    return message is not None and AUTHENTICATION_PATTERN.search(message) is not None


def _classify_error(result: dict, message):
    if result.get("subtype") == "error_max_turns":
        return "turn_limit"
    if result.get("is_error") and _names_rate_limit(message):
        return "rate_limit"
    if result.get("is_error") and _names_authentication_failure(message):
        return "authentication"
    if result.get("is_error") or str(result.get("subtype", "")).startswith(ERROR_SUBTYPE_PREFIX):
        return "execution"
    return None


def _read_declared_outcome(message) -> str:
    last_line = (message or "").rstrip().rpartition("\n")[2].lstrip()
    return END_DECLARATIONS.get(last_line, UNDECLARED)


def _decide_outcome(result: dict, error_class, message) -> str:
    if error_class is not None:
        return "failed"
    if result.get("terminal_reason") == HOOK_STOPPED:
        return SOFT_LIMIT
    return _read_declared_outcome(message)


def _read_steps(result: dict):
    if result.get("origin", {}).get("kind") == TASK_NOTIFICATION_ORIGIN:
        return None
    return result.get("num_turns")


def _parse_result(request: dict) -> dict:
    result_events = _read_result_events(request["stdout"])
    if not result_events:
        return describe_unreadable_output(request["stderr"])
    result = result_events[-1]
    message = result.get("result")
    error_class = _classify_error(result, message)
    outcome = _decide_outcome(result, error_class, message)
    return {
        "schema_version": SCHEMA_VERSION,
        "outcome": outcome,
        "turns": _read_steps(result),
        "usage": _read_usage(result),
        "session_id": result.get("session_id"),
        "duration_ms": _sum_durations(result_events),
        "cost_usd": result.get("total_cost_usd"),
        "error_class": error_class,
        "reset": _read_reset(message) if error_class == "rate_limit" else None,
        "message": message if error_class is not None or outcome == BLOCKED_OUTCOME else None,
    }


def _read_identifying_argument(item: dict):
    tool_input = item.get("input", {})
    return next((tool_input[name] for name in IDENTIFYING_ARGUMENTS if name in tool_input), None)


def _summarise_tool_call(item: dict) -> str:
    argument = _read_identifying_argument(item)
    return item["name"] if argument is None else f"{item['name']} {argument}"


def _read_content_actions(event: dict) -> list[dict]:
    actions = []
    for item in event["message"]["content"]:
        if item.get("type") == "tool_use":
            actions.append({"kind": "tool", "summary": _summarise_tool_call(item)})
        elif item.get("type") == "text":
            actions.append({"kind": "text", "summary": item["text"].partition("\n")[0]})
    return actions


def _read_event_actions(event: dict) -> list[dict]:
    if event.get("type") == "assistant":
        return _read_content_actions(event)
    if event.get("type") == "result":
        message = event.get("result")
        return [{"kind": "result", "summary": _decide_outcome(event, _classify_error(event, message), message)}]
    return []


def _read_events(output: str) -> list[dict]:
    return [_read_event(line) for line in output.splitlines()]


def _read_actions(request: dict) -> dict:
    actions = [action for event in _read_events(request["output"]) for action in _read_event_actions(event)]
    return {"schema_version": SCHEMA_VERSION, "actions": actions}


def _read_recorded_acts(request: dict) -> dict:
    result_events = _read_result_events(request["output"])
    session_usage = _read_usage(result_events[-1]) if result_events else None
    return read_claude_code_acts(_read_events(request["output"]), session_usage)


def _name_project_directory(worktree: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", worktree)


def _read_message_usage(message: dict):
    usage = message.get("usage")
    if usage is None:
        return None
    return {counter: usage[counter] for counter in USAGE_COUNTERS}


def _list_content_items(content, item_type: str) -> list[dict]:
    if isinstance(content, str):
        return []
    return [item for item in content if item.get("type") == item_type]


def _list_tool_uses(content) -> list[dict]:
    return _list_content_items(content, "tool_use")


def _mark_tool_result(item: dict) -> dict:
    output = item.get("content")
    text = output if isinstance(output, str) else ""
    truncation = TRUNCATION_PATTERN.match(text)
    return {
        "refused": bool(item.get("is_error")) and REFUSAL_PATTERN.search(text) is not None,
        "truncated": None if truncation is None else truncation[1],
    }


def _describe_tool_exchanges(content) -> dict:
    calls = [{"tool": item["name"], "input": item.get("input", {})} for item in _list_tool_uses(content)]
    results = [_mark_tool_result(item) for item in _list_content_items(content, "tool_result")]
    return {**({"calls": calls} if calls else {}), **({"results": results} if results else {})}


def _describe_message(entry: dict) -> dict:
    message = entry["message"]
    content = message["content"]
    return {
        "role": message["role"],
        "timestamp": entry.get("timestamp"),
        "content": content,
        "tool_calls": len(_list_tool_uses(content)),
        "tools": [
            {"name": item["name"], "target": _read_identifying_argument(item)} for item in _list_tool_uses(content)
        ],
        "id": message.get("id"),
        "usage": _read_message_usage(message),
        **_describe_tool_exchanges(content),
    }


def _reads_as_json(line: str) -> bool:
    try:
        json.loads(line)
    except ValueError:
        return False
    return True


def _split_written_lines(content: str) -> list[str]:
    written, _, last_line = content.rpartition("\n")
    if _reads_as_json(last_line):
        return content.splitlines()
    return written.splitlines()


def _read_messages(lines: list[str]) -> list[dict]:
    entries = [json.loads(line) for line in lines if line.strip()]
    return [_describe_message(entry) for entry in entries if entry.get("type") in TRANSCRIPT_MESSAGE_TYPES]


def _read_transcript(path: Path) -> list[dict]:
    try:
        return _read_messages(_split_written_lines(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise BrigadeError(f"unreadable transcript at {path}: {error}") from None


def _read_transcripts(request: dict) -> dict:
    session_id = request["session_id"]
    project_directory = Path(request["home"]) / ".claude" / "projects" / _name_project_directory(request["worktree"])
    path = project_directory / f"{session_id}.jsonl"
    if not path.exists():
        raise BrigadeError(f"no transcript of session {session_id} at {path}")
    subagent_paths = (project_directory / session_id / SUBAGENTS_DIRECTORY).glob(SUBAGENT_TRANSCRIPTS)
    return {
        "schema_version": SCHEMA_VERSION,
        "messages": _read_transcript(path),
        "subagents": [{"messages": _read_transcript(subagent_path)} for subagent_path in subagent_paths],
    }


def answer(operation: str, request: dict) -> dict:
    if operation == "probe":
        return _probe(request)
    if operation == "launch-argv":
        return _build_command(request, ["--session-id", request["session_id"]])
    if operation == "resume-argv":
        return _build_command(request, ["--resume", request["session_id"]])
    if operation == "parse-result":
        return _parse_result(request)
    if operation == "transcripts":
        return _read_transcripts(request)
    if operation == "actions":
        return _read_actions(request)
    if operation == "recorded-acts":
        return _read_recorded_acts(request)
    raise BrigadeError(f"the claude-code client adapter does not answer {operation}")
