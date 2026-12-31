OPTION_PREFIX = "-"
PATH_SEPARATOR = "/"
DIRECTORY_NAMES = ("", ".", "..")


def is_tool_name(name: str) -> bool:
    return (
        name not in DIRECTORY_NAMES
        and PATH_SEPARATOR not in name
        and not name.startswith(OPTION_PREFIX)
        and name.isprintable()
    )
