import unittest

from brigade.waves.describe_plan_merge import describe_plan_merge
from tests.unit.waves.plan_merge_test_case import BRANCH_FOUND, BRANCH_NOT_FOUND, PlanMergeTestCase


class DescribePlanMergeTest(PlanMergeTestCase):
    def test_should_name_the_command_while_the_main_branch_lacks_the_plan(self):
        # Arrange
        self.script_plan_branch(BRANCH_FOUND)
        self.script_main_lacking_the_milestone()

        # Act
        command = describe_plan_merge(self.runtime, self.configuration, self.create_plan())

        # Assert
        self.assertEqual(command, "git -C /srv/shop merge plan/shop_r1")

    def test_should_name_no_command_once_the_main_branch_holds_the_plan(self):
        # Arrange
        self.script_plan_branch(BRANCH_FOUND)
        self.script_main_holding_the_milestone()

        # Act
        command = describe_plan_merge(self.runtime, self.configuration, self.create_plan())

        # Assert
        self.assertIsNone(command)

    def test_should_name_no_command_once_the_plan_branch_is_gone(self):
        # Arrange
        self.script_plan_branch(BRANCH_NOT_FOUND)
        self.script_main_lacking_the_milestone()

        # Act
        command = describe_plan_merge(self.runtime, self.configuration, self.create_plan())

        # Assert
        self.assertIsNone(command)

    def test_should_name_no_command_on_a_forge_whose_pull_request_the_user_merges(self):
        # Arrange
        self.script_plan_branch(BRANCH_FOUND)
        self.script_main_lacking_the_milestone()

        # Act
        command = describe_plan_merge(self.runtime, self.configuration, self.create_plan(forge="github"))

        # Assert
        self.assertIsNone(command)


if __name__ == "__main__":
    unittest.main()
