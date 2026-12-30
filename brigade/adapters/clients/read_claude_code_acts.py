import json
import re

from brigade.errors import BrigadeError

SCHEMA_VERSION = 1
TOKEN_WEIGHTS = {
    "input_tokens": 1,
    "output_tokens": 5,
    "cache_creation_input_tokens": 2,
    "cache_read_input_tokens": 0.05,
}
SHAPE_OF_TOOL = {
    "Bash": "shell",
    "Read": "read",
    "Grep": "search",
    "Glob": "search",
    "WebSearch": "search",
    "WebFetch": "search",
    "Edit": "edit",
    "Write": "edit",
    "NotebookEdit": "edit",
    "Monitor": "wait",
}
OTHER_SHAPE = "other"
SHELL_SHAPE = "shell"
TEXT_SHAPE = "text"
CALL_ITEM = "tool_use"
RESULT_ITEM = "tool_result"
TEXT_ITEM = "text"
TARGET_ARGUMENTS = ("file_path", "notebook_path", "path")
PAGING_ARGUMENTS = ("offset", "limit")
OVERSIZED_OUTPUT = re.compile(r"^<persisted-output>\n.*?Full output saved to: (\S+)", re.DOTALL)
BACKGROUND_OUTPUT = re.compile(r"(?:being written to|full output): (\S+\.output)")
KILLED = re.compile(r"^Exit code (?:137|143)\b")
NO_RESULT = {
    "answered_at": None,
    "result": "absent",
    "result_size": 0,
    "output": "",
    "output_path": None,
    "failed": False,
}


def _describe_act(turn: int, instant: str, item: dict, result: dict) -> dict:
    tool_input = item.get("input", {})
    shape = SHAPE_OF_TOOL.get(item["name"], OTHER_SHAPE) if item["type"] == CALL_ITEM else TEXT_SHAPE
    return {
        "turn": turn,
        "shape": shape,
        "command": tool_input.get("command") if shape == SHELL_SHAPE else None,
        "target": next((tool_input[name] for name in TARGET_ARGUMENTS if name in tool_input), None),
        "issued_at": instant,
        **result,
    }


def _read_result_text(content: str | list) -> str:
    if isinstance(content, str):
        return content
    return "".join(item["text"] for item in content if item["type"] == TEXT_ITEM)


def _find_kept_output(text: str, details: dict) -> tuple[str, str | None] | None:
    if "backgroundTaskId" in details:
        written_to = BACKGROUND_OUTPUT.search(text)
        return "background", None if written_to is None else written_to[1]
    oversized = OVERSIZED_OUTPUT.match(text)
    return None if oversized is None else ("oversized", oversized[1])


def _tell_result(text: str, details: dict, tool_input: dict) -> tuple[str, str | None]:
    kept_elsewhere = _find_kept_output(text, details)
    if kept_elsewhere is not None:
        return kept_elsewhere
    if details.get("interrupted") or KILLED.match(text):
        return "killed", None
    return "cut" if any(name in tool_input for name in PAGING_ARGUMENTS) else "whole", None


def _describe_result(event: dict, item: dict, tool_input: dict) -> dict:
    details = event.get("tool_use_result")
    text = _read_result_text(item["content"])
    result, output_path = _tell_result(text, details if isinstance(details, dict) else {}, tool_input)
    return {
        "answered_at": event["timestamp"],
        "result": result,
        "result_size": len(text),
        "output": text,
        "output_path": output_path,
        "failed": bool(item.get("is_error")),
    }


def _read_messages(events: list[dict]) -> list[dict]:
    messages = []
    for event in events:
        if event.get("type") == "result" and messages:
            messages[-1]["finished"] = True
        if event.get("type") != "assistant":
            continue
        message = event["message"]
        if not messages or messages[-1]["id"] != message["id"]:
            messages.append({"id": message["id"], "instants": [], "finished": False, "items": []})
        messages[-1]["usage"] = {counter: message["usage"][counter] for counter in TOKEN_WEIGHTS}
        messages[-1]["instants"].append(event["timestamp"])
        messages[-1]["items"].extend((event["timestamp"], item) for item in message["content"])
    return messages


def _read_results(events: list[dict], inputs: dict[str, dict]) -> dict[str, dict]:
    return {
        item["tool_use_id"]: _describe_result(event, item, inputs[item["tool_use_id"]])
        for event in events
        if event.get("type") == "user" and isinstance(event["message"]["content"], list)
        for item in event["message"]["content"]
        if item["type"] == RESULT_ITEM
    }


def _list_items(message: dict, kind: str) -> list[tuple[str, dict]]:
    return [(instant, item) for instant, item in message["items"] if item["type"] == kind]


def _list_acts(messages: list[dict], results: dict[str, dict]) -> list[dict]:
    acts = []
    for turn, message in enumerate(messages):
        issued = _list_items(message, CALL_ITEM) or _list_items(message, TEXT_ITEM)[:1]
        acts.extend(
            _describe_act(turn, instant, item, results.get(item.get("id"), NO_RESULT)) for instant, item in issued
        )
    return acts


def _measure_what_it_shows(message: dict) -> int:
    texts = [item["text"] for _, item in _list_items(message, TEXT_ITEM)]
    calls = [json.dumps(item["input"], ensure_ascii=False) for _, item in _list_items(message, CALL_ITEM)]
    return sum(map(len, [*texts, *calls]))


def _describe_turns(messages: list[dict], session_usage: dict | None) -> list[dict]:
    shown = [_measure_what_it_shows(message) for message in messages]
    usages = [message["usage"] for message in messages]
    if session_usage is not None and sum(shown) > 0:
        output_tokens = session_usage["output_tokens"]
        usages = [
            {**usage, "output_tokens": round(output_tokens * share / sum(shown))}
            for usage, share in zip(usages, shown, strict=True)
        ]
    return [
        {"message_instants": message["instants"], "finished": message["finished"], "usage": usage}
        for message, usage in zip(messages, usages, strict=True)
    ]


def read_claude_code_acts(events: list[dict], session_usage: dict | None) -> dict:
    try:
        messages = _read_messages(events)
        inputs = {item["id"]: item["input"] for message in messages for _, item in _list_items(message, CALL_ITEM)}
        acts = _list_acts(messages, _read_results(events, inputs))
        turns = _describe_turns(messages, session_usage)
    except (KeyError, TypeError) as error:
        raise BrigadeError(f"unreadable output of claude-code: {error!r}") from None
    return {
        "schema_version": SCHEMA_VERSION,
        "cut": not any(event.get("type") == "result" for event in events),
        "started_at": None,
        "token_weights": TOKEN_WEIGHTS,
        "turns": turns,
        "acts": acts,
    }
