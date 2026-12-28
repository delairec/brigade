import hashlib

from brigade.system.paths import Paths

NO_CONFIGURATION = None


def digest_configuration(paths: Paths) -> str | None:
    if not paths.configuration_file.exists():
        return NO_CONFIGURATION
    return hashlib.sha256(paths.configuration_file.read_bytes()).hexdigest()
