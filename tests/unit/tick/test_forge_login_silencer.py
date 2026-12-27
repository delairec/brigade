import unittest

from brigade.system.login_silenced import LoginSilenced
from brigade.tick.forge_login_silencer import ForgeLoginSilencer
from tests.unit.forge_double import ForgeDouble

SILENCED = frozenset({"octo-review"})
NO_RUNTIME = None


def create_forge() -> ForgeDouble:
    return ForgeDouble(
        {
            "read_login_environment": lambda request: {"schema_version": 1, "environment": {"GH_TOKEN": "of-octo-cli"}},
            "merge_pull_request": lambda request: {"schema_version": 1, "merged": True},
        }
    )


class ForgeLoginSilencerTest(unittest.TestCase):
    def test_should_refuse_to_ask_the_token_of_a_silenced_login(self):
        # Arrange
        forge = create_forge()
        silencer = ForgeLoginSilencer(forge, SILENCED)

        # Act
        with self.assertRaises(LoginSilenced) as refusal:
            silencer.read_login_environment({"schema_version": 1, "login": "octo-review"}, NO_RUNTIME)

        # Assert
        self.assertEqual(
            str(refusal.exception), "the login octo-review is not asked again: it did not answer the last tick"
        )
        self.assertEqual(forge.requests, [])

    def test_should_ask_the_forge_the_token_of_another_login(self):
        # Arrange
        silencer = ForgeLoginSilencer(create_forge(), SILENCED)

        # Act
        answer = silencer.read_login_environment({"schema_version": 1, "login": "octo-cli"}, NO_RUNTIME)

        # Assert
        self.assertEqual(answer, {"schema_version": 1, "environment": {"GH_TOKEN": "of-octo-cli"}})

    def test_should_leave_the_other_operations_to_the_forge(self):
        # Arrange
        silencer = ForgeLoginSilencer(create_forge(), SILENCED)

        # Act
        answer = silencer.merge_pull_request({"number": 7}, NO_RUNTIME)

        # Assert
        self.assertEqual(answer, {"schema_version": 1, "merged": True})
