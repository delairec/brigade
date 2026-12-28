from brigade.waves.describe_forge_account_exit import describe_forge_account_exit
from brigade.waves.describe_unanswered_logins import describe_unanswered_logins
from brigade.waves.unanswered_login import UnansweredLogin


def describe_account_park_document(wave: str, halt: dict, since: str) -> str:
    unanswered = tuple(UnansweredLogin.from_document(login) for login in halt["unanswered_logins"])
    return (
        f"parked since {since}: {describe_unanswered_logins(unanswered)};"
        f" {describe_forge_account_exit(wave, unanswered)}"
    )
