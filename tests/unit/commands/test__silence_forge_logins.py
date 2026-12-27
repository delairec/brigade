import unittest

from brigade.commands._silence_forge_logins import silence_forge_logins
from brigade.system.login_silenced import LoginSilenced
from tests.unit.forge_double import ForgeDouble

SILENCED = frozenset({"octo-review"})
NO_RUNTIME = None
NO_OPERATION = {}


def resolve_plugin(kind: str, name: str, **options):
    return ForgeDouble(NO_OPERATION) if kind == "forge" else (kind, name, options)


class SilenceForgeLoginsTest(unittest.TestCase):
    def test_should_silence_the_logins_of_the_forge_it_resolves(self):
        # Arrange
        forge = silence_forge_logins(resolve_plugin, SILENCED)("forge", "github")

        # Act
        with self.assertRaises(LoginSilenced) as refusal:
            forge.read_login_environment({"schema_version": 1, "login": "octo-review"}, NO_RUNTIME)

        # Assert
        self.assertIn("octo-review", str(refusal.exception))

    def test_should_resolve_a_plugin_of_another_kind_as_it_is(self):
        # Act
        client = silence_forge_logins(resolve_plugin, SILENCED)("client", "claude-code", places=("here",))

        # Assert
        self.assertEqual(client, ("client", "claude-code", {"places": ("here",)}))
