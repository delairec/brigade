def _describe_move(kept: str | None, seen: str | None) -> str:
    if seen is None:
        return "is gone"
    return "appeared" if kept is None else "moved"


def find_moved_ref(refs: dict[str, dict[str, str | None]], heads: dict[str, dict[str, str]]) -> str | None:
    return next(
        (
            f"{branch} of {project} {_describe_move(kept, seen.get(branch))}"
            for project, seen in heads.items()
            for branch, kept in refs.get(project, {}).items()
            if seen.get(branch) != kept
        ),
        None,
    )
