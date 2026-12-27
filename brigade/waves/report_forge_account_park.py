import sys

from brigade.waves.describe_forge_account_exit import describe_forge_account_exit
from brigade.waves.describe_unanswered_logins import describe_unanswered_logins
from brigade.waves.unanswered_login import UnansweredLogin


def report_forge_account_park(wave: str, unanswered: tuple[UnansweredLogin, ...]) -> None:
    sys.stderr.write(
        f"brigade tick: the wave {wave} is parked: {describe_unanswered_logins(unanswered)};"
        f" {describe_forge_account_exit(wave, unanswered)}\n"
    )
