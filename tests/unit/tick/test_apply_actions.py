import unittest
from dataclasses import dataclass

from brigade.errors import BrigadeError, CommandFailed
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.tick.apply_actions import AppliedActions, apply_actions
from brigade.tick.head_proof import HeadProof, HoldingHead
from brigade.tick.last_cycle import HeldAction


@dataclass(frozen=True)
class LaunchRunDouble:
    project: str
    wave: str
    task: str


@dataclass(frozen=True)
class LaunchStudyDouble:
    study: str


def ignore_pass(acted: TickAction) -> None:
    pass


class FailingExecutorDouble:
    def __init__(self, failing: object, error: BrigadeError):
        self.failing = failing
        self.error = error
        self.executed = []

    def execute(self, action: object) -> None:
        if action == self.failing:
            raise self.error
        self.executed.append(action)


class ApplyActionsTest(unittest.TestCase):
    def test_should_apply_no_decision_as_no_action(self):
        # Arrange
        no_decisions = ()
        no_executors = {}
        failures = []

        # Act
        applied = apply_actions(no_decisions, no_executors, failures.append, ignore_pass)

        # Assert
        self.assertEqual(applied, AppliedActions(applied=0, failed=()))

    def test_should_refuse_an_action_it_has_no_executor_for(self):
        # Arrange
        decisions = (LaunchStudyDouble(study="health"),)
        no_executors = {}
        failures = []

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            apply_actions(decisions, no_executors, failures.append, ignore_pass)

        # Assert
        self.assertEqual(str(refusal.exception), "the tick has no executor for the action LaunchStudyDouble")

    def test_should_hand_each_action_to_the_executor_of_its_type_and_count_them(self):
        # Arrange
        first, second = LaunchStudyDouble(study="health"), LaunchStudyDouble(study="costs")
        executed = []
        failures = []

        # Act
        applied = apply_actions((first, second), {LaunchStudyDouble: executed.append}, failures.append, ignore_pass)

        # Assert
        self.assertEqual(applied, AppliedActions(applied=2, failed=()))
        self.assertEqual(executed, [first, second])


class ApplyActionsHeldByAHeadTest(unittest.TestCase):
    def test_should_name_the_action_a_head_holds_beside_those_applied(self):
        # Arrange
        launch = LaunchRunDouble(project="shop", wave="shop_w1", task="S3")
        red_main = HoldingHead(branch="main", proof=HeadProof(commit="0123abc", state="red", failed_commands=("make",)))
        failures = []

        # Act
        applied = apply_actions((launch,), {LaunchRunDouble: lambda action: red_main}, failures.append, ignore_pass)

        # Assert
        self.assertEqual(
            applied, AppliedActions(applied=1, failed=(), held=(HeldAction(action=launch, held_by=red_main),))
        )

    def test_should_hold_no_action_whose_executor_answers_the_event_it_recorded(self):
        # Arrange
        resume = LaunchRunDouble(project="shop", wave="shop_w1", task="S3")
        recorded_event = {"type": "wave.resumed", "wave": "shop_w1"}
        failures = []

        # Act
        applied = apply_actions(
            (resume,), {LaunchRunDouble: lambda action: recorded_event}, failures.append, ignore_pass
        )

        # Assert
        self.assertEqual(applied, AppliedActions(applied=1, failed=(), held=()))


class ApplyActionsNamingThoseThatPassedTest(unittest.TestCase):
    def test_should_name_as_passed_no_action_that_failed_or_that_a_head_holds(self):
        # Arrange
        passing = LaunchStudyDouble(study="health")
        failing = LaunchRunDouble(project="shop", wave="shop_w1", task="S3")
        held = LaunchRunDouble(project="shop", wave="shop_w1", task="S4")
        red_main = HoldingHead(branch="main", proof=HeadProof(commit="0123abc", state="red", failed_commands=("make",)))
        holding = FailingExecutorDouble(failing, BrigadeError("no answer"))
        executors = {
            LaunchStudyDouble: lambda action: None,
            LaunchRunDouble: lambda action: holding.execute(action) or red_main,
        }
        failures, passed = [], []

        # Act
        apply_actions((passing, failing, held), executors, failures.append, passed.append)

        # Assert
        self.assertEqual(passed, [TickAction(action="LaunchStudyDouble", study="health")])


class ApplyActionsWithAFailingActionTest(unittest.TestCase):
    def test_should_apply_the_actions_that_follow_a_failed_one(self):
        # Arrange
        failing = LaunchRunDouble(project="tidepool", wave="tidepool_w16", task="T7")
        following = LaunchRunDouble(project="shop", wave="shop_w1", task="S3")
        executor = FailingExecutorDouble(
            failing, CommandFailed(("git", "worktree", "add"), 128, "fatal: already exists")
        )
        failures = []

        # Act
        applied = apply_actions((failing, following), {LaunchRunDouble: executor.execute}, failures.append, ignore_pass)

        # Assert
        self.assertEqual(applied, AppliedActions(applied=1, failed=(failing,)))
        self.assertEqual(executor.executed, [following])

    def test_should_record_the_failed_action_its_project_wave_and_task_and_the_error(self):
        # Arrange
        failing = LaunchRunDouble(project="tidepool", wave="tidepool_w16", task="T7")
        executor = FailingExecutorDouble(
            failing, CommandFailed(("git", "worktree", "add"), 128, "fatal: already exists")
        )
        failures = []

        # Act
        apply_actions((failing,), {LaunchRunDouble: executor.execute}, failures.append, ignore_pass)

        # Assert
        self.assertEqual(
            failures,
            [
                TickActionFailed(
                    action="LaunchRunDouble",
                    project="tidepool",
                    wave="tidepool_w16",
                    task="T7",
                    error="git worktree add exited 128: fatal: already exists",
                    names_its_object=True,
                )
            ],
        )

    def test_should_record_the_study_of_an_action_that_names_no_project_wave_or_task(self):
        # Arrange
        failing = LaunchStudyDouble(study="health")
        executor = FailingExecutorDouble(failing, BrigadeError("the study health is not defined"))
        failures = []

        # Act
        apply_actions((failing,), {LaunchStudyDouble: executor.execute}, failures.append, ignore_pass)

        # Assert
        self.assertEqual(
            failures,
            [
                TickActionFailed(
                    action="LaunchStudyDouble",
                    study="health",
                    error="the study health is not defined",
                    names_its_object=True,
                )
            ],
        )
