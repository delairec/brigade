from dataclasses import dataclass

from brigade.system.registered_tool import RegisteredTool

ARGUMENT_SEPARATOR = "="
PROGRESS_SECTION = "Progress so far"
TOOLS_SECTION = "Registered tools"
TOOLS_LEAD = "The user registered these programs, and each overrides the PATH: call it by its name alone."
NOTES_SECTION = "Notes handed to the run"
END_OF_SEGMENT = (
    "End your final message on one of these lines: brigade-end: done once the work is delivered,"
    " brigade-end: handed_over when a next segment resumes it from the progress file,"
    " brigade-end: blocked when it waits for a ruling."
)


@dataclass(frozen=True)
class BriefParts:
    progress: str | None
    notes: tuple[dict, ...]
    procedure: str
    procedure_body: str
    arguments: dict
    brief: str | None
    progress_description: str
    budget: int
    tools: tuple[RegisteredTool, ...] = ()


def _render_section(title: str, text: str) -> str:
    return f"# {title}\n\n{text.strip()}\n"


def _render_tool(tool: RegisteredTool) -> str:
    fallback = "" if tool.found else ", not found, so the PATH is used in its place"
    return f"- {tool.name}: {tool.path}{fallback}"


def compose_brief(parts: BriefParts) -> str:
    sections = []
    if parts.progress is not None:
        sections.append((PROGRESS_SECTION, parts.progress))
    if parts.notes:
        sections.append((NOTES_SECTION, "\n".join(f"- {note['at']}: {note['text']}" for note in parts.notes)))
    sections.append((f"Procedure {parts.procedure}", parts.procedure_body))
    if parts.arguments:
        lines = "\n".join(f"{key}{ARGUMENT_SEPARATOR}{value}" for key, value in parts.arguments.items())
        sections.append(("Arguments", lines))
    if parts.brief is not None:
        sections.append(("Brief", parts.brief))
    if parts.tools:
        sections.append((TOOLS_SECTION, "\n".join([TOOLS_LEAD, *(_render_tool(tool) for tool in parts.tools)])))
    sections.append(("Progress file", parts.progress_description))
    sections.append(("Budget", f"{parts.budget} turns, the cap of your role for this segment."))
    sections.append(("End of segment", END_OF_SEGMENT))
    return "\n".join(_render_section(title, text) for title, text in sections)
