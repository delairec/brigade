from brigade.waves.unanswered_login import REFUSED, UnansweredLogin


def describe_forge_account_exit(wave: str, unanswered: tuple[UnansweredLogin, ...]) -> str:
    refused = [login.login for login in unanswered if login.finding == REFUSED]
    if not refused:
        return "it resumes by itself once the account answers"
    noun = "login" if len(refused) == 1 else "logins"
    return f"repair the {noun} {', '.join(refused)}, then run brigade wave resume {wave}"
