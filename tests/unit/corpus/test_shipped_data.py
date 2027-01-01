import unittest

from brigade.corpus.shipped_data import SHIPPED_PROJECT_SCHEMA, SHIPPED_SCHEMA


class ShippedDataTest(unittest.TestCase):
    def test_should_leave_the_plan_of_a_request_to_the_user_by_default(self):
        # Act
        schema = SHIPPED_SCHEMA.read_text(encoding="utf-8")

        # Assert
        policy = schema.partition("SCHEMA POLICY\n")[2].partition("\nSCHEMA ")[0]
        self.assertIn("\tFIELD PLAN_REVIEW ask|auto\n\t\tDEFAULT ask\n", policy)

    def test_should_declare_the_recipe_entity_in_the_schema_brigade_installs_in_a_project(self):
        # Act
        lines = SHIPPED_PROJECT_SCHEMA.read_text(encoding="utf-8").splitlines()

        # Assert
        self.assertIn("SCHEMA RECIPE", lines)

    def test_should_declare_the_five_kinds_of_step_an_order_runs_and_the_keys_of_no_other(self):
        # Act
        schema = SHIPPED_PROJECT_SCHEMA.read_text(encoding="utf-8")

        # Assert
        recipe = schema.partition("SCHEMA RECIPE\n")[2].partition("\nSCHEMA ")[0]
        self.assertIn("\tFIELD STEP collect|command|gate|judge|output\n", recipe)
        self.assertIn("a parameter of the collector or of the preflight", recipe)
        self.assertNotRegex(recipe, r"\t\tFIELD (RECIPE|ENTITY|OP) ")
