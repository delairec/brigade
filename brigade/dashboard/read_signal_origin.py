from dataclasses import dataclass

from brigade.inbox.fingerprint_action_on_hold import ACTION_ON_HOLD_KIND
from brigade.ledger.describe_tick_action import describe_tick_action
from brigade.ledger.tick_action import TickAction

SEPARATOR = ":"
NO_PROJECT = "-"
NO_WAVE = None
SCAN_KIND = "scan"
STALL_KIND = "stall"
CHECK_RUN_KIND = "check_run"
FOLLOWED_CHECK_KINDS = ("optional_check", "missing_check")
TOOL_KINDS = ("tool_gone", "tool_replaced")
REGISTERED_TOOLS = "Registered tools"
GROUPS = {
    STALL_KIND: "Stalls",
    CHECK_RUN_KIND: "Check runs",
    ACTION_ON_HOLD_KIND: "Actions on hold",
    "optional_check": "Optional checks",
    "missing_check": "Checks never started",
    "note": "Notes",
    "review_thread": "Review threads",
}


@dataclass(frozen=True)
class SignalOrigin:
    group: str
    subject: str
    wave: str | None
    last_action: str | None = None


def _name_check_run(fingerprint: str) -> str:
    _, _, subject, written = fingerprint.split(SEPARATOR, 3)
    check = written.rpartition(SEPARATOR)[0]
    return f"PR {subject} · {check}" if subject.isdigit() else f"{subject} · {check}"


def _describe_tool(tool: dict) -> str:
    gone = f"{tool['name']} is gone from {tool['path']}"
    if tool["replaced_by"] is not None:
        return f"{gone}: the tick registered {tool['replaced_by']}"
    if tool["candidates"]:
        return f"{gone}: which one replaces it?"
    return f"{gone}: register it again with {tool['command']}"


def read_signal_origin(signal: dict) -> SignalOrigin:
    kind = signal["kind"]
    fingerprint = signal["fingerprint"]
    if kind == SCAN_KIND:
        scan, _, subject = fingerprint.split(SEPARATOR, 2)
        return SignalOrigin(group=f"Scan {scan}", subject=subject, wave=NO_WAVE)
    if kind == STALL_KIND:
        _, _, wave, task = fingerprint.split(SEPARATOR, 3)
        return SignalOrigin(group=GROUPS[kind], subject=task, wave=wave, last_action=signal["last_action"])
    if kind == CHECK_RUN_KIND:
        return SignalOrigin(group=GROUPS[kind], subject=_name_check_run(fingerprint), wave=NO_WAVE)
    if kind == ACTION_ON_HOLD_KIND:
        acted = describe_tick_action(TickAction.from_document(signal["on_hold"]))
        return SignalOrigin(group=GROUPS[kind], subject=acted, wave=NO_WAVE)
    if kind in FOLLOWED_CHECK_KINDS:
        return SignalOrigin(group=GROUPS[kind], subject=fingerprint.split(SEPARATOR, 2)[2], wave=NO_WAVE)
    if kind in TOOL_KINDS:
        return SignalOrigin(group=REGISTERED_TOOLS, subject=_describe_tool(signal["registered_tool"]), wave=NO_WAVE)
    return SignalOrigin(group=GROUPS.get(kind, kind), subject=signal["project"] or NO_PROJECT, wave=NO_WAVE)
