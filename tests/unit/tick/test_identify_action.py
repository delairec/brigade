import unittest

from brigade.ledger.task_pr_opened import TaskPrOpened
from brigade.ledger.tick_action import TickAction
from brigade.studies.milestone_report_order import MilestoneReportOrder
from brigade.studies.task_report_order import TaskReportOrder
from brigade.tick.actions import (
    CarryOpenedPullRequest,
    LaunchOrder,
    LaunchStudy,
    LaunchVerification,
    PauseWave,
    ProfileKeptSegment,
    RebaseMilestone,
    RemoveIntegrationBranch,
    RemoveLeftover,
    ReportMilestone,
    ReportTask,
)
from brigade.tick.identify_action import identify_action


class IdentifyActionTest(unittest.TestCase):
    def test_should_name_the_kind_of_the_action_and_all_it_acts_on(self):
        # Arrange
        no_waves, no_tasks = (), ()
        milestone_report = MilestoneReportOrder("shop", "M1", "integration/M1", no_waves, no_tasks)
        task_report = TaskReportOrder(project="shop", task="S3", wave="shop_w1", branch="fix/S3")
        for action, expected in [
            (LaunchStudy(study="health"), TickAction(action="LaunchStudy", study="health")),
            (LaunchOrder(order="prune"), TickAction(action="LaunchOrder", order="prune")),
            (PauseWave(wave="shop_w1", reason="quota", resume_at=None), TickAction(action="PauseWave", wave="shop_w1")),
            (
                RebaseMilestone(project="shop", milestone="M1", branch="integration/M1"),
                TickAction(action="RebaseMilestone", project="shop", milestone="M1", branch="integration/M1"),
            ),
            (
                LaunchVerification(project="shop", wave="shop_w1", task="S3", pr=4, worktree="/shop/S3"),
                TickAction(action="LaunchVerification", project="shop", wave="shop_w1", task="S3"),
            ),
            (
                ReportMilestone(order=milestone_report),
                TickAction(action="ReportMilestone", project="shop", milestone="M1", branch="integration/M1"),
            ),
            (
                ReportTask(order=task_report),
                TickAction(action="ReportTask", project="shop", wave="shop_w1", task="S3", branch="fix/S3"),
            ),
            (
                RemoveIntegrationBranch(project="shop", branch="integration/M1", worktree="/shop/M1"),
                TickAction(action="RemoveIntegrationBranch", project="shop", branch="integration/M1"),
            ),
            (
                RemoveLeftover(project="shop", branch=None, worktree="/shop/S3"),
                TickAction(action="RemoveLeftover", project="shop", worktree="/shop/S3"),
            ),
            (
                ProfileKeptSegment(run="20261007T090000Z-b70a01", segment=2),
                TickAction(action="ProfileKeptSegment", run="20261007T090000Z-b70a01", segment=2),
            ),
        ]:
            with self.subTest(type(action).__name__):
                # Act
                identified = identify_action(action)

                # Assert
                self.assertEqual(identified, expected)

    def test_should_name_the_task_of_a_pull_request_carried_into_another_wave(self):
        # Arrange
        opened = TaskPrOpened(project="shop", wave="shop_w1", task="S3", pr=4, branch="fix/S3", login="octo-cli")

        # Act
        identified = identify_action(CarryOpenedPullRequest(wave="shop_w2", opened=opened))

        # Assert
        self.assertEqual(
            identified,
            TickAction(action="CarryOpenedPullRequest", project="shop", wave="shop_w2", task="S3", branch="fix/S3"),
        )
