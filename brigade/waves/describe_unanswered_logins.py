from brigade.waves.unanswered_login import NOT_GIVEN, OUT_OF_REACH, REFUSED, UnansweredLogin

CAUSES = {
    NOT_GIVEN: "the keyring of this machine did not give the token of the login {login}",
    OUT_OF_REACH: "the forge could not be reached to check the login {login}",
    REFUSED: "the token of the login {login} is refused by the forge",
}
NOT_ASKED_YET = "the next tick asks it again"


def describe_unanswered_logins(unanswered: tuple[UnansweredLogin, ...]) -> str:
    causes = "; ".join(CAUSES[login.finding].format(login=login.login) for login in unanswered)
    return f"the forge account does not answer: {causes or NOT_ASKED_YET}"
