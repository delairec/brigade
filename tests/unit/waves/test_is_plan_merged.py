import unittest

from brigade.waves.is_plan_merged import is_plan_merged
from tests.unit.waves.plan_merge_test_case import PlanMergeTestCase


class IsPlanMergedTest(PlanMergeTestCase):
    def test_should_find_the_plan_merged_once_the_main_branch_holds_its_milestone_whatever_its_ancestry(self):
        # Arrange
        self.script_main_holding_the_milestone()

        # Act
        merged = is_plan_merged(self.runtime, self.configuration, self.create_plan())

        # Assert
        self.assertTrue(merged)
        self.assertNotIn(("git", "merge-base", "--is-ancestor", "plan/shop_r1", "main"), self.processes.list_argvs())

    def test_should_find_the_plan_not_merged_while_the_main_branch_lacks_its_milestone(self):
        # Arrange
        self.script_main_lacking_the_milestone()

        # Act
        merged = is_plan_merged(self.runtime, self.configuration, self.create_plan())

        # Assert
        self.assertFalse(merged)


if __name__ == "__main__":
    unittest.main()
