from pathlib import Path


def read_links(directory: Path) -> dict[str, str]:
    return {entry.name: str(entry.readlink()) for entry in directory.iterdir()}
