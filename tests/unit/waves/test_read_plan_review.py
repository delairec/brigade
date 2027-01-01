import tempfile
import unittest
from pathlib import Path

from brigade.waves.read_plan_review import read_plan_review
from tests.unit.commands.command_runtime import write_operational_corpus
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.scripted_processes import ScriptedProcesses


class ReadPlanReviewTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.processes = ScriptedProcesses()
        write_operational_corpus(self.root)
        self.runtime = create_test_runtime(create_test_paths(self.root), run_process=self.processes)

    def answer_policies(self, policies: dict) -> None:
        self.processes.answer_entities(self.root / "config", "POLICY", policies)

    def test_should_ask_under_a_policy_naming_no_plan_review(self):
        # Arrange
        self.answer_policies({"shop_policy": (("PROJECT", "@PROJECT.shop"), ("WAVE_START", "auto"))})

        # Act
        review = read_plan_review(self.runtime, "shop")

        # Assert
        self.assertEqual(review, "ask")

    def test_should_ask_for_a_project_no_policy_names(self):
        # Arrange
        self.answer_policies({"depot_policy": (("PROJECT", "@PROJECT.depot"), ("PLAN_REVIEW", "auto"))})

        # Act
        review = read_plan_review(self.runtime, "shop")

        # Assert
        self.assertEqual(review, "ask")

    def test_should_leave_the_merge_to_brigade_under_a_policy_writing_it(self):
        # Arrange
        self.answer_policies({"shop_policy": (("PROJECT", "@PROJECT.shop"), ("PLAN_REVIEW", "auto"))})

        # Act
        review = read_plan_review(self.runtime, "shop")

        # Assert
        self.assertEqual(review, "auto")


if __name__ == "__main__":
    unittest.main()
