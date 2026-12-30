from dataclasses import fields

from brigade.ledger.tick_action import TickAction
from brigade.tick.actions import CarryOpenedPullRequest, ReportMilestone, ReportTask

KIND_FIELD = "action"
WORKTREE_FIELD = "worktree"
NAMING_KINDS = (str, int)
HOLDERS = {ReportMilestone: "order", ReportTask: "order", CarryOpenedPullRequest: "opened"}


def _read_names(holder: object) -> dict[str, str | int]:
    named = {field.name: getattr(holder, field.name, None) for field in fields(TickAction) if field.name != KIND_FIELD}
    return {name: value for name, value in named.items() if isinstance(value, NAMING_KINDS)}


def identify_action(action: object) -> TickAction:
    names = _read_names(action)
    if type(action) in HOLDERS:
        names = {**_read_names(getattr(action, HOLDERS[type(action)])), **names}
    if "task" in names or "branch" in names:
        names.pop(WORKTREE_FIELD, None)
    return TickAction(action=type(action).__name__, **names)
