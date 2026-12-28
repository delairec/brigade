import unittest

from brigade.waves.describe_forge_account_exit import describe_forge_account_exit
from brigade.waves.unanswered_login import UnansweredLogin

TOKENLESS = UnansweredLogin(login="octo-cli", finding="token_not_given")
UNREACHED = UnansweredLogin(login="octo-cli", finding="forge_out_of_reach")
REFUSED = UnansweredLogin(login="octo-review", finding="token_refused")
REFUSED_TOO = UnansweredLogin(login="octo-build", finding="token_refused")


class DescribeForgeAccountExitTest(unittest.TestCase):
    def test_should_leave_the_wave_to_resume_by_itself_unless_a_token_is_refused(self):
        # Arrange
        rows = [
            ("a token not given", (TOKENLESS,), "it resumes by itself once the account answers"),
            ("a forge out of reach", (UNREACHED,), "it resumes by itself once the account answers"),
            (
                "a refused token",
                (TOKENLESS, REFUSED),
                "repair the login octo-review, then run brigade wave resume shop_w1",
            ),
            (
                "two refused tokens",
                (REFUSED, REFUSED_TOO),
                "repair the logins octo-review, octo-build, then run brigade wave resume shop_w1",
            ),
        ]
        for name, unanswered, expected in rows:
            with self.subTest(name):
                # Act
                described = describe_forge_account_exit("shop_w1", unanswered)

                # Assert
                self.assertEqual(described, expected)
