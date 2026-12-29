import unittest
from datetime import UTC, datetime

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.tick_action import TickAction
from brigade.tick.build_snapshot import HandedOverRun, ProjectFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.hold_launches import hold_launches
from brigade.tick.plan_launches import HeldTask, plan_launches
from brigade.waves.read_wave_pause import WavePause
from tests.unit.tick.fail_launch import LAUNCH_OF_S3

NOW = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
NO_HALT = {}
S3 = TaskFacts(name="S3", branch="fix/S3")
S4 = TaskFacts(name="S4", branch="fix/S4")
HELD_S3 = HeldTask(
    project="shop",
    wave="shop_w1",
    task="S3",
    cause="its launch failed 3 times in a row, brigade tries again at 2026-10-19T09:50:00Z",
)


def create_snapshot(*tasks: TaskFacts, states: dict | None = None) -> Snapshot:
    wave = WaveFacts(project="shop", wave="shop_w1", base="main", tasks=tasks, states=states or {})
    return Snapshot(now=NOW, waves=(wave,), projects=(ProjectFacts(name="shop", slots=1),))


def create_series(acted: TickAction) -> ActionSeries:
    return ActionSeries(
        acted=acted,
        project="shop",
        error="fatal: already exists",
        failures=3,
        first=datetime(2026, 10, 19, 8, 40, tzinfo=UTC),
        last=datetime(2026, 10, 19, 8, 50, tzinfo=UTC),
    )


class HoldLaunchesTest(unittest.TestCase):
    def test_should_name_the_task_not_launched_with_its_cause_and_leave_its_slot_to_the_next(self):
        # Act
        plan = plan_launches(hold_launches(create_snapshot(S3, S4), (create_series(LAUNCH_OF_S3),)), NO_HALT)

        # Assert
        self.assertEqual(plan.held, (HELD_S3,))
        launch_of_s3, launch_of_s4 = plan.launches
        self.assertEqual(launch_of_s3.task, "S3")
        self.assertEqual(launch_of_s4.task, "S4")

    def test_should_name_a_task_whose_relaunch_is_on_hold(self):
        # Arrange
        relaunched = TaskFacts(name="S3", branch="fix/S3", stopped_by_login=True)

        # Act
        plan = plan_launches(
            hold_launches(create_snapshot(relaunched, states={"S3": "running"}), (create_series(LAUNCH_OF_S3),)),
            NO_HALT,
        )

        # Assert
        self.assertEqual(plan.held, (HELD_S3,))

    def test_should_plan_no_launch_on_hold_in_a_wave_that_is_halted(self):
        # Arrange
        halts = {"shop_w1": WavePause(reason="client_login", resume_at=None)}

        # Act
        plan = plan_launches(hold_launches(create_snapshot(S3), (create_series(LAUNCH_OF_S3),)), halts)

        # Assert
        self.assertEqual(plan.launches, ())

    def test_should_hold_no_task_for_another_action_on_hold(self):
        # Arrange
        handed_over = TaskFacts(name="S3", branch="fix/S3", handed_over_run=HandedOverRun(run="r1", segments=2))
        verification = TickAction(action="LaunchVerification", project="shop", wave="shop_w1", task="S3")
        for case, task, acted in [
            ("the launch where the run resumes", handed_over, LAUNCH_OF_S3),
            ("the verification", S3, verification),
        ]:
            with self.subTest(case):
                # Act
                plan = plan_launches(hold_launches(create_snapshot(task), (create_series(acted),)), NO_HALT)

                # Assert
                self.assertEqual(plan.held, ())
