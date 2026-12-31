import unittest

from brigade.forge_checks.required_checks_keeper import RequiredChecksKeeper
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge
from tests.unit.forge_double import ForgeDouble


class RequiredChecksKeeperTest(unittest.TestCase):
    def test_should_ask_the_forge_once_for_the_required_checks_of_each_branch(self):
        # Arrange
        forge = create_required_checks_forge({"main": ["unit"], "integration/carts": ["lint"]})
        keeper = RequiredChecksKeeper(forge)
        runtime = create_test_runtime()
        of_main = {"repository": "/srv/oak", "branch": "main"}
        of_the_milestone = {"repository": "/srv/oak", "branch": "integration/carts"}
        keeper.list_required_checks(of_main, runtime)
        keeper.list_required_checks(of_the_milestone, runtime)

        # Act
        answer = keeper.list_required_checks(of_main, runtime)

        # Assert
        self.assertEqual(answer, {"schema_version": 1, "checks": ["unit"]})
        self.assertEqual(forge.list_requests("list_required_checks"), [of_main, of_the_milestone])

    def test_should_lack_the_required_checks_of_a_forge_that_knows_none(self):
        # Arrange
        no_answer: dict = {}
        keeper = RequiredChecksKeeper(ForgeDouble(no_answer))

        # Act
        knows_required_checks = hasattr(keeper, "list_required_checks")

        # Assert
        self.assertFalse(knows_required_checks)

    def test_should_hand_any_other_operation_to_the_forge(self):
        # Arrange
        keeper = RequiredChecksKeeper(ForgeDouble({"describe_account": lambda request: {"login": "octo"}}))

        # Act
        answer = keeper.describe_account({}, create_test_runtime())

        # Assert
        self.assertEqual(answer, {"login": "octo"})
