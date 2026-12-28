import unittest

from brigade.errors import ToolFailure
from brigade.waves.ask_bound_logins import AskedLogins, BoundLogins, ask_bound_logins
from brigade.waves.unanswered_login import UnansweredLogin
from tests.unit.create_test_runtime import create_test_runtime

NONE_HELD = frozenset()
NO_TOKEN_REFUSED = ()
DIGEST_OF_THE_REVIEW_LOGIN = "ad83d56af9182ddb28b7aaad779a15e9b9e92dfeddca6be17c060a44cc3eac88"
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


def ask(
    forge: AccountForgeDouble, held_logins: frozenset = NONE_HELD, refused_tokens: tuple = NO_TOKEN_REFUSED
) -> AskedLogins:
    return ask_bound_logins(
        BoundLogins(
            logins=BOTH_LOGINS, forges={"github": forge}, held_logins=held_logins, refused_tokens=refused_tokens
        ),
        create_test_runtime(),
    )


class AskBoundLoginsTest(unittest.TestCase):
    def test_should_ask_every_token_then_the_account_of_each_once_and_find_every_login_answering(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, BOTH_ACCOUNTS)

        # Act
        asked = ask(forge)

        # Assert
        self.assertEqual(asked.unanswered, ())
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
                asked = ask(forge)

                # Assert
                self.assertEqual(asked.unanswered, (UnansweredLogin(login="octo-cli", finding="token_not_given"),))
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
                asked = ask(forge)

                # Assert
                self.assertEqual(asked.unanswered, (UnansweredLogin(login="octo-review", finding=finding),))

    def test_should_find_answering_a_login_the_forge_names_in_another_case(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, {**BOTH_ACCOUNTS, "token-of-cli": {"login": "Octo-CLI"}})

        # Act
        asked = ask(forge)

        # Assert
        self.assertEqual(asked.unanswered, ())

    def test_should_never_send_again_a_token_the_forge_refused(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, BOTH_ACCOUNTS)

        # Act
        asked = ask(forge, refused_tokens=(DIGEST_OF_THE_REVIEW_LOGIN,))

        # Assert
        self.assertEqual(
            asked,
            AskedLogins(
                unanswered=(UnansweredLogin(login="octo-review", finding="token_refused"),),
                refused_tokens=(DIGEST_OF_THE_REVIEW_LOGIN,),
            ),
        )
        self.assertEqual(forge.asked, [("token", "octo-cli"), ("token", "octo-review"), ("account", "token-of-cli")])

    def test_should_add_the_token_the_forge_refuses_to_those_it_refused_before(self):
        # Arrange
        forge = AccountForgeDouble(BOTH_TOKENS, {**BOTH_ACCOUNTS, "token-of-review": {"login": None, "refused": True}})

        # Act
        asked = ask(forge, refused_tokens=("digest-of-an-earlier-token",))

        # Assert
        self.assertEqual(asked.refused_tokens, ("digest-of-an-earlier-token", DIGEST_OF_THE_REVIEW_LOGIN))

    def test_should_ask_the_other_token_of_a_login_whose_first_the_forge_refused(self):
        # Arrange
        forge = AccountForgeDouble(
            {**BOTH_TOKENS, "octo-review": "token-of-the-repaired-review"},
            {**BOTH_ACCOUNTS, "token-of-the-repaired-review": {"login": "octo-review"}},
        )

        # Act
        asked = ask(forge, refused_tokens=(DIGEST_OF_THE_REVIEW_LOGIN,))

        # Assert
        self.assertEqual(asked, AskedLogins(unanswered=(), refused_tokens=(DIGEST_OF_THE_REVIEW_LOGIN,)))

    def test_should_keep_refused_a_held_login_whatever_the_keyring_gives(self):
        # Arrange
        rows = [("another token", "token-of-the-repaired-review"), ("no token", NO_TOKEN)]
        for name, token in rows:
            with self.subTest(name):
                forge = AccountForgeDouble({**BOTH_TOKENS, "octo-review": token}, BOTH_ACCOUNTS)

                # Act
                asked = ask(forge, held_logins=frozenset({"octo-review"}))

                # Assert
                self.assertEqual(
                    asked,
                    AskedLogins(
                        unanswered=(UnansweredLogin(login="octo-review", finding="token_refused"),), refused_tokens=()
                    ),
                )
                self.assertEqual(
                    forge.asked, [("token", "octo-cli"), ("token", "octo-review"), ("account", "token-of-cli")]
                )
