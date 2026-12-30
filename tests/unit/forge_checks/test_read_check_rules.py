import unittest

from brigade.corpus.read_entities import EntityField
from brigade.forge_checks.check_rules import CheckRules
from brigade.forge_checks.read_check_rules import read_check_rules
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_project_forge import create_project_forge
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge
from tests.unit.forge_double import ForgeDouble

COUNTS_ALL = "COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED"


class ReadCheckRulesTest(unittest.TestCase):
    def test_should_require_the_checks_the_forge_requires_on_the_branch(self):
        # Arrange
        forge = create_required_checks_forge({"main": ["unit", "lint"], "integration/carts": ["unit"]})

        # Act
        rules = read_check_rules(create_project_forge(forge), "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(rules, CheckRules(required=("unit",), counts_every_run=False))

    def test_should_read_a_branch_that_requires_no_check_with_the_list_of_the_main_branch(self):
        # Arrange
        forge = create_required_checks_forge({"main": ["unit", "lint"]})

        # Act
        rules = read_check_rules(create_project_forge(forge), "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(rules, CheckRules(required=("unit", "lint"), counts_every_run=False))

    def test_should_ask_once_for_the_checks_of_the_main_branch(self):
        # Arrange
        forge = create_required_checks_forge({"main": ["unit"]})

        # Act
        read_check_rules(create_project_forge(forge), "main", create_test_runtime())

        # Assert
        self.assertEqual(
            forge.list_requests("list_required_checks"),
            [
                {
                    "schema_version": 1,
                    "repository": "/srv/oak",
                    "branch": "main",
                    "environment": {"GH_TOKEN": "token-of-octo"},
                }
            ],
        )

    def test_should_count_every_run_of_a_project_whose_main_branch_requires_no_check_unless_it_says_false(self):
        for fields, expected_count in [
            ((), True),
            ((EntityField(name=COUNTS_ALL, value="true"),), True),
            ((EntityField(name=COUNTS_ALL, value="false"),), False),
        ]:
            with self.subTest(fields=fields):
                # Arrange
                forge = create_required_checks_forge({"integration/carts": ["unit"]})

                # Act
                rules = read_check_rules(
                    create_project_forge(forge, *fields), "integration/carts", create_test_runtime()
                )

                # Assert
                self.assertEqual(rules, CheckRules(required=(), counts_every_run=expected_count))

    def test_should_not_read_the_boolean_where_the_main_branch_requires_a_check(self):
        # Arrange
        forge = create_required_checks_forge({"main": ["unit"]})
        access = create_project_forge(forge, EntityField(name=COUNTS_ALL, value="true"))

        # Act
        rules = read_check_rules(access, "main", create_test_runtime())

        # Assert
        self.assertEqual(rules, CheckRules(required=("unit",), counts_every_run=False))

    def test_should_read_a_forge_that_knows_no_required_check_as_a_main_branch_that_requires_none(self):
        # Arrange
        no_operation: dict = {}

        # Act
        rules = read_check_rules(create_project_forge(ForgeDouble(no_operation)), "main", create_test_runtime())

        # Assert
        self.assertEqual(rules, CheckRules(required=(), counts_every_run=True))
