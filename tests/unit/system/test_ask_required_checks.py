import unittest

from brigade.errors import BrigadeError
from brigade.system.ask_required_checks import RequiredChecksQuery, ask_required_checks
from tests.unit.forge_double import ForgeDouble

NO_RUNTIME_NEEDED = None
QUERY = RequiredChecksQuery(repository="/projects/shop", branch="main", environment={"GH_TOKEN": "token-of-octo-cli"})


class AskRequiredChecksTest(unittest.TestCase):
    def test_should_answer_the_checks_the_forge_requires_on_the_branch(self):
        # Arrange
        forge = ForgeDouble({"list_required_checks": lambda request: {"schema_version": 1, "checks": ["unit"]}})

        # Act
        checks = ask_required_checks(forge, "github", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(checks, ("unit",))

    def test_should_name_the_repository_the_branch_and_the_login_to_the_forge(self):
        # Arrange
        forge = ForgeDouble({"list_required_checks": lambda request: {"schema_version": 1, "checks": []}})

        # Act
        ask_required_checks(forge, "github", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(
            forge.list_requests("list_required_checks"),
            [
                {
                    "schema_version": 1,
                    "repository": "/projects/shop",
                    "branch": "main",
                    "environment": {"GH_TOKEN": "token-of-octo-cli"},
                }
            ],
        )

    def test_should_answer_no_check_for_a_forge_that_knows_no_required_check(self):
        # Arrange
        no_operation: dict = {}
        forge = ForgeDouble(no_operation)

        # Act
        checks = ask_required_checks(forge, "forgejo", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(checks, ())

    def test_should_refuse_an_answer_lacking_the_checks_naming_the_forge(self):
        # Arrange
        forge = ForgeDouble({"list_required_checks": lambda request: {"schema_version": 1}})

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            ask_required_checks(forge, "github", QUERY, NO_RUNTIME_NEEDED)

        # Assert
        self.assertEqual(
            str(refusal.exception), "forge plugin github answered list_required_checks: lacks the key checks"
        )
