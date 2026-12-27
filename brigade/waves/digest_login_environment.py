import json

from brigade.system.digest_text import digest_text


def digest_login_environment(environment: dict) -> str:
    return digest_text(json.dumps(environment, sort_keys=True))
