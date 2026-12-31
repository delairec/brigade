import unittest
from datetime import UTC, datetime

from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts
from brigade.tick.actions import RebaseMilestone
from brigade.tick.build_snapshot import MilestoneFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.head_proof import HeadProof, HoldingHead
from brigade.tick.last_cycle import HeldAction, LastCycle
from brigade.tick.list_never_started_checks import list_never_started_checks

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
REBASE_M4 = RebaseMilestone(project="oak", milestone="M4", branch="integration/carts")
LINT_NEVER_STARTED = CheckConclusion(name="lint", conclusion="not_started")
NO_ACTION = ()


def create_pull_request(number: int, state: str, *checks: CheckConclusion) -> PullRequestFacts:
    return PullRequestFacts(
        number=number,
        state=state,
        checks=checks,
        review=None,
        behind=False,
        head="0123abc",
        base="main",
        updated_at=NOW,
    )


def create_held(state: str) -> HeldAction:
    return HeldAction(
        action=REBASE_M4,
        held_by=HoldingHead(branch="main", proof=HeadProof(commit="0123abc", state=state, failed_commands=("wiki",))),
    )


class ListNeverStartedChecksTest(unittest.TestCase):
    def test_should_list_the_checks_never_started_on_the_open_pull_requests_and_on_the_blocked_heads(self):
        # Arrange
        snapshot = Snapshot(
            now=NOW,
            waves=(
                WaveFacts(
                    project="oak",
                    wave="oak_w1",
                    base="main",
                    tasks=(
                        TaskFacts(
                            name="B1",
                            branch="feature/B1",
                            pull_request=create_pull_request(
                                12, "open", LINT_NEVER_STARTED, CheckConclusion(name="unit", conclusion="success")
                            ),
                        ),
                        TaskFacts(
                            name="B2",
                            branch="feature/B2",
                            pull_request=create_pull_request(13, "merged", LINT_NEVER_STARTED),
                        ),
                        TaskFacts(name="B3", branch="feature/B3"),
                    ),
                    states={},
                ),
            ),
            projects=(),
            milestones=(
                MilestoneFacts(
                    project="oak",
                    milestone="M4",
                    branch="integration/carts",
                    pull_request=create_pull_request(14, "open", LINT_NEVER_STARTED),
                ),
            ),
        )
        last_cycle = LastCycle(
            snapshot=snapshot, actions=NO_ACTION, held=(create_held("blocked"), create_held("pending"))
        )

        # Act
        never_started = list_never_started_checks(last_cycle)

        # Assert
        self.assertEqual(
            never_started,
            (
                NeverStartedCheck(project="oak", check="lint", place="pull request 12"),
                NeverStartedCheck(project="oak", check="lint", place="pull request 14"),
                NeverStartedCheck(project="oak", check="wiki", place="main"),
            ),
        )
