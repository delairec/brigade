import unittest

from brigade.errors import ToolFailure
from brigade.waves.ask_bound_logins import BoundLogins, ask_bound_logins
from brigade.waves.unanswered_login import UnansweredLogin
from tests.unit.create_test_runtime import create_test_runtime

NONE_REFUSED = frozenset()
NO_TOKEN = None


class AccountForgeDouble:
    def __init__(self, tokens: dict, accounts: dict):
        self.tokens = tokens
        self.accounts = accounts
        self.asked = []

    def read_login_environment(self, request: dict, runtime) -> dict:
        self.asked.append(("token", request["login"]))
        token = self.tokens[request["login"]]
        if isinstance(token, ToolFailure):
            raise token
        return {"schema_version": 1, "environment": None if token is None else {"GH_TOKEN": token}}

    def describe_account(self, request: dict, runtime) -> dict:
        token = request["environment"]["GH_TOKEN"]
        self.asked.append(("account", token))
        answer = self.accounts[token]
        if isinstance(answer, ToolFailure):
            raise answer
        return {"schema_version": 1, **answer}


BOTH_TOKENS = {"octo-cli": "token-of-cli", "octo-review": "token-of-review"}
BOTH_ACCOUNTS = {"token-of-cli": {"login": "octo-cli"}, "token-of-review": {"login": "octo-review"}}
BOTH_LOGINS = ("octo-cli", "octo-review")


def ask(forge: AccountForgeDouble, refused: frozenset = NONE_REFUSED) -> tuple:
    return ask_bound_logins(
        BoundLogins(logins=BOTH_LOGINS, forges={"github": forge}, refused=refused), create_test_runtime()
    )


class AskBoundLoginsTest(unittest.TestCase):
    def test_should_ask_every_token_then_the_account_of_each_once_and_find_every_login_answering(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, BOTH_ACCOUNTS)

        # Act
        unanswered = ask(forge)

        # Assert
        self.assertEqual(unanswered, ())
        self.assertEqual(
            forge.asked,
            [
                ("token", "octo-cli"),
                ("token", "octo-review"),
                ("account", "token-of-cli"),
                ("account", "token-of-review"),
            ],
        )

    def test_should_send_nothing_to_the_forge_while_a_token_is_not_given(self):
        # Arrange
        rows = [
            ("not given", NO_TOKEN),
            ("not given in time", ToolFailure("gh auth token timed out after 10 s")),
        ]
        for name, token in rows:
            with self.subTest(name):
                forge = AccountForgeDouble({**BOTH_TOKENS, "octo-cli": token}, BOTH_ACCOUNTS)

                # Act
                unanswered = ask(forge)

                # Assert
                self.assertEqual(unanswered, (UnansweredLogin(login="octo-cli", finding="token_not_given"),))
                self.assertEqual(forge.asked, [("token", "octo-cli"), ("token", "octo-review")])

    def test_should_tell_a_token_the_forge_refuses_from_a_forge_out_of_reach(self):
        # Arrange
        rows = [
            ("a refusal", {"login": None, "refused": True}, "token_refused"),
            ("a token of another account", {"login": "ada"}, "token_refused"),
            ("no answer", {"login": None}, "forge_out_of_reach"),
            ("no answer in time", ToolFailure("gh auth status timed out after 10 s"), "forge_out_of_reach"),
        ]
        for name, account, finding in rows:
            with self.subTest(name):
                forge = AccountForgeDouble(BOTH_TOKENS, {**BOTH_ACCOUNTS, "token-of-review": account})

                # Act
                unanswered = ask(forge)

                # Assert
                self.assertEqual(unanswered, (UnansweredLogin(login="octo-review", finding=finding),))

    def test_should_find_answering_a_login_the_forge_names_in_another_case(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, {**BOTH_ACCOUNTS, "token-of-cli": {"login": "Octo-CLI"}})

        # Act
        unanswered = ask(forge)

        # Assert
        self.assertEqual(unanswered, ())

    def test_should_never_send_again_a_token_the_forge_refused(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, BOTH_ACCOUNTS)

        # Act
        unanswered = ask(forge, refused=frozenset({"octo-review"}))

        # Assert
        self.assertEqual(unanswered, (UnansweredLogin(login="octo-review", finding="token_refused"),))
        self.assertEqual(forge.asked, [("token", "octo-cli"), ("token", "octo-review"), ("account", "token-of-cli")])

    def test_should_keep_refused_a_login_whose_token_is_no_longer_given(self):
        # Arrange
        forge = AccountForgeDouble({**BOTH_TOKENS, "octo-review": NO_TOKEN}, BOTH_ACCOUNTS)

        # Act
        unanswered = ask(forge, refused=frozenset({"octo-review"}))

        # Assert
        self.assertEqual(unanswered, (UnansweredLogin(login="octo-review", finding="token_refused"),))
