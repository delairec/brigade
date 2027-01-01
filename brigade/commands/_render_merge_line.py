def render_merge_line(command: str | None) -> list[str]:
    return [] if command is None else [f"to merge: {command}"]
