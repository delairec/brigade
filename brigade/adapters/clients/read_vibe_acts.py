from datetime import UTC, datetime

from brigade.errors import BrigadeError

SCHEMA_VERSION = 1
MS_PER_S = 1000
SHAPE_OF_TOOL = {
    "bash": "shell",
    "read_file": "read",
    "grep": "search",
    "web_search": "search",
    "web_fetch": "search",
    "edit": "edit",
    "write_file": "edit",
}
OTHER_SHAPE = "other"
TEXT_SHAPE = "text"
TARGET_ARGUMENTS = ("path", "file_path")
PRINTED_FIELDS = ("stdout", "stderr", "content")
KILLED_EXIT_CODES = (-9, -15, 137, 143)
COMPLETED = "completed"
FINISHED_REASON = "stop"
CREATION_NOT_RECORDED = None
NO_WEIGHTS = None
NO_RESULT = {
    "answered_at": None,
    "result": "absent",
    "result_size": 0,
    "output": "",
    "output_path": None,
    "failed": False,
}


def _date(instant_ms: int) -> str:
    return datetime.fromtimestamp(instant_ms / MS_PER_S, UTC).isoformat(timespec="milliseconds")


def _list_entries(record: dict) -> list[dict]:
    if record["type"] != "projection_delta":
        return []
    return [change["entry"] for change in record["payload"]["delta"] if "entry" in change]


def _tell_result(content: dict) -> str:
    if content.get("returncode") in KILLED_EXIT_CODES:
        return "killed"
    return "cut" if content.get("was_truncated") else "whole"


def _describe_result(entry: dict) -> dict:
    output = entry["state"]["output"]
    content = output.get("structured_content", {})
    text = "".join(content.get(name) or "" for name in PRINTED_FIELDS)
    return {
        "answered_at": _date(entry["updatedAt"]),
        "result": _tell_result(content),
        "result_size": len(text),
        "output": text,
        "output_path": None,
        "failed": output["type"] != "success" or bool(content.get("returncode")),
    }


def _describe_effect(entry: dict, turn: int) -> dict:
    tool_input = entry["detail"]["input"]
    return {
        "turn": turn,
        "shape": SHAPE_OF_TOOL.get(entry["detail"]["toolName"].rpartition(".")[2], OTHER_SHAPE),
        "command": tool_input.get("command"),
        "target": next((tool_input[name] for name in TARGET_ARGUMENTS if name in tool_input), None),
        "issued_at": _date(entry["createdAt"]),
        **(_describe_result(entry) if entry["generationStatus"] == COMPLETED else NO_RESULT),
    }


def _describe_text(turn: int, issued_at: str | None) -> dict:
    return {
        "turn": turn,
        "shape": TEXT_SHAPE,
        "command": None,
        "target": None,
        "issued_at": issued_at,
        **NO_RESULT,
    }


def _describe_turn(completion: dict, instant: str | None) -> dict:
    usage = completion["usage"]
    return {
        "message_instants": [] if instant is None else [instant],
        "finished": completion["finish_reason"] == FINISHED_REASON,
        "usage": {
            "input_tokens": usage["input_tokens"] - usage["cached_input_tokens"],
            "output_tokens": usage["output_tokens"],
            "cache_creation_input_tokens": CREATION_NOT_RECORDED,
            "cache_read_input_tokens": usage["cached_input_tokens"],
        },
    }


def _find_next_date(records: list[dict]) -> str | None:
    dates = (entry["createdAt"] for record in records for entry in _list_entries(record))
    return next(map(_date, dates), None)


def _holds_text_alone(completion: dict) -> bool:
    kinds = {part["type"] for part in completion["parts"]}
    return "text" in kinds and "tool_call" not in kinds


def _read_turns_and_acts(records: list[dict]) -> tuple[list[dict], list[dict]]:
    completions = {
        record["payload"]["action_id"]
        for record in records
        if record["type"] == "action_intent" and record["payload"]["kind"] == "completion"
    }
    turns = []
    acts = {}
    for position, record in enumerate(records):
        if record["type"] == "action_result" and record["payload"]["action_id"] in completions:
            completion = record["payload"]["result"]["result"]
            instant = _find_next_date(records[position + 1 :])
            if _holds_text_alone(completion):
                acts[record["payload"]["action_id"]] = _describe_text(len(turns), instant)
            turns.append(_describe_turn(completion, instant))
        for entry in _list_entries(record):
            if entry["type"] == "effect":
                issued = acts.get(entry["id"], {"turn": len(turns) - 1})
                acts[entry["id"]] = _describe_effect(entry, issued["turn"])
    return turns, list(acts.values())


def read_vibe_acts(records: list[dict]) -> dict:
    try:
        turns, acts = _read_turns_and_acts(records)
        started_at = _find_next_date(records)
    except (KeyError, TypeError) as error:
        raise BrigadeError(f"unreadable journal of vibe: {error!r}") from None
    return {
        "schema_version": SCHEMA_VERSION,
        "cut": not turns or not turns[-1]["finished"],
        "started_at": started_at,
        "token_weights": NO_WEIGHTS,
        "turns": turns,
        "acts": acts,
    }
