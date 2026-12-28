from dataclasses import dataclass

from brigade.system.validate_document import Field
from brigade.tick.plan_launches import HeldTask

DOCUMENT_SCHEMA_VERSION = 1
TEXT = Field(kinds=(str,))
TASKS_NOT_LAUNCHED_SHAPE = {
    "schema_version": Field(kinds=(int,), values=(DOCUMENT_SCHEMA_VERSION,)),
    "ts": TEXT,
    "tasks": Field(
        kinds=(list,),
        items=Field(kinds=(dict,), fields={"project": TEXT, "wave": TEXT, "task": TEXT, "cause": TEXT}),
    ),
}


@dataclass(frozen=True)
class TasksNotLaunched:
    ts: str
    tasks: tuple[HeldTask, ...]

    @classmethod
    def from_document(cls, document: dict) -> "TasksNotLaunched":
        return cls(ts=document["ts"], tasks=tuple(HeldTask.from_document(task) for task in document["tasks"]))

    def to_document(self) -> dict:
        return {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "ts": self.ts,
            "tasks": [task.to_document() for task in self.tasks],
        }
