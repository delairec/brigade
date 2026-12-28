import re

NO_MILESTONE = "-"
_TASK = re.compile(r"^TASK (\S+)$((?:\n\t.*$)*)", re.MULTILINE)
_MILESTONE = re.compile(r"^\tMILESTONE @MILESTONE\.(\S+)$", re.MULTILINE)


def _read_milestone(fields: str) -> str:
    milestone = _MILESTONE.search(fields)
    return NO_MILESTONE if milestone is None else milestone.group(1)


def read_task_milestones(tasks: str) -> dict[str, str]:
    return {name: _read_milestone(fields) for name, fields in _TASK.findall(tasks)}
