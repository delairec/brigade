import unittest

from brigade.waves.name_plan_branch import name_plan_branch


class NamePlanBranchTest(unittest.TestCase):
    def test_should_name_the_branch_after_the_request(self):
        # Act
        branch = name_plan_branch("shop_r1")

        # Assert
        self.assertEqual(branch, "plan/shop_r1")


if __name__ == "__main__":
    unittest.main()
