import contextlib
import io
import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.tick.plan_to_merge import PlanToMerge
from brigade.tick.read_plans_to_merge import read_plans_to_merge
from tests.unit.waves.plan_merge_test_case import BRANCH_FOUND, PlanMergeTestCase

READ_REQUESTS = ("awawa", "status", "REQUEST", "--where", "STATUS==planned", "--json")
GIT_FAILED = 128


class ReadPlansToMergeTest(PlanMergeTestCase):
    def script_planned_requests(self, requests: dict) -> None:
        self.processes.answer_entities(
            self.runtime.paths.config_root, "REQUEST", requests, conditions=("STATUS==planned",)
        )

    def script_the_planned_request_of_shop(self) -> None:
        self.script_planned_requests(
            {"shop_r1": (("PROJECT", "@PROJECT.shop"), ("STATUS", "planned"), ("MILESTONE", "M1"))}
        )

    def test_should_name_the_command_of_a_plan_the_main_branch_lacks(self):
        # Arrange
        self.script_the_planned_request_of_shop()
        self.script_plan_branch(BRANCH_FOUND)
        self.script_main_lacking_the_milestone()

        # Act
        plans = read_plans_to_merge(self.runtime, self.configuration, (self.create_plan().project,))

        # Assert
        self.assertEqual(plans, (PlanToMerge(project="shop", merge_command="git -C /srv/shop merge plan/shop_r1"),))

    def test_should_name_nothing_once_the_main_branch_holds_the_plan(self):
        # Arrange
        self.script_the_planned_request_of_shop()
        self.script_plan_branch(BRANCH_FOUND)
        self.script_main_holding_the_milestone()

        # Act
        plans = read_plans_to_merge(self.runtime, self.configuration, (self.create_plan().project,))

        # Assert
        self.assertEqual(plans, ())

    def test_should_leave_out_the_request_of_a_project_the_tick_does_not_read(self):
        # Arrange
        self.script_the_planned_request_of_shop()
        depot = Entity(name="depot", fields=(EntityField(name="PATH", value="/srv/depot"),))

        # Act
        plans = read_plans_to_merge(self.runtime, self.configuration, (depot,))

        # Assert
        self.assertEqual(plans, ())

    def test_should_read_no_request_while_every_project_is_on_a_forge(self):
        # Arrange
        self.script_planned_requests({})

        # Act
        read_plans_to_merge(self.runtime, self.configuration, (self.create_plan(forge="github").project,))

        # Assert
        self.assertNotIn((*READ_REQUESTS, str(self.runtime.paths.config_root)), self.processes.list_argvs())

    def test_should_skip_a_plan_whose_project_git_cannot_read_and_say_so(self):
        # Arrange
        self.script_the_planned_request_of_shop()
        self.script_plan_branch(GIT_FAILED)
        stderr = io.StringIO()

        # Act
        with contextlib.redirect_stderr(stderr):
            plans = read_plans_to_merge(self.runtime, self.configuration, (self.create_plan().project,))

        # Assert
        self.assertEqual(plans, ())
        self.assertIn("brigade tick: the plan of @REQUEST.shop_r1 skipped: ", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
