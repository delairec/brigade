import unittest

from brigade.waves.describe_unanswered_logins import describe_unanswered_logins
from brigade.waves.unanswered_login import UnansweredLogin

TOKENLESS = UnansweredLogin(login="octo-cli", finding="token_not_given")
UNREACHED = UnansweredLogin(login="octo-cli", finding="forge_out_of_reach")
REFUSED = UnansweredLogin(login="octo-review", finding="token_refused")


class DescribeUnansweredLoginsTest(unittest.TestCase):
    def test_should_name_each_login_and_what_the_last_tick_found_of_it(self):
        # Arrange
        rows = [
            (
                (TOKENLESS,),
                (
                    "the forge account does not answer: the keyring of this machine did not give the token of the login"
                    " octo-cli"
                ),
            ),
            (
                (UNREACHED,),
                "the forge account does not answer: the forge could not be reached to check the login octo-cli",
            ),
            (
                (REFUSED,),
                "the forge account does not answer: the token of the login octo-review is refused by the forge",
            ),
            (
                (UNREACHED, REFUSED),
                (
                    "the forge account does not answer: the forge could not be reached to check the login octo-cli;"
                    " the token of the login octo-review is refused by the forge"
                ),
            ),
            ((), "the forge account does not answer: the next tick asks it again"),
        ]
        for unanswered, expected in rows:
            with self.subTest(expected):
                # Act
                described = describe_unanswered_logins(unanswered)

                # Assert
                self.assertEqual(described, expected)
