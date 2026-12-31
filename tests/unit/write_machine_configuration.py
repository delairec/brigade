from pathlib import Path

from brigade.system.paths import Paths


def write_machine_configuration(paths: Paths, content: str) -> Path:
    paths.config_root.mkdir(parents=True, exist_ok=True)
    paths.configuration_file.write_text(content, encoding="utf-8")
    return paths.configuration_file
