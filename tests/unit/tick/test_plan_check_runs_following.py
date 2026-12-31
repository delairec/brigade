import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.tick.actions import FollowCheckRuns
from brigade.tick.plan_check_runs_following import plan_check_runs_following
from tests.unit.forge_checks.create_observed_check_run import create_observed_check_run

UNIT_OF_OAK = create_observed_check_run("unit", "success")
UNIT_OF_ELM = create_observed_check_run("unit", "success", repository="/srv/elm")
LINT_OF_OAK = NeverStartedCheck(project="oak", check="lint", place="main")
LINT_OF_ELM = NeverStartedCheck(project="elm", check="lint", place="main")


def create_project(name: str, forge: str, status: str) -> Entity:
    return Entity(
        name=name,
        fields=(
            EntityField(name="PATH", value=f"/srv/{name}"),
            EntityField(name="FORGE", value=forge),
            EntityField(name="STATUS", value=status),
        ),
    )


class PlanCheckRunsFollowingTest(unittest.TestCase):
    def test_should_hand_each_project_on_a_forge_its_own_check_runs_and_blocked_heads(self):
        # Arrange
        projects = (create_project("oak", "github", "active"), create_project("elm", "github", "active"))

        # Act
        actions = plan_check_runs_following(projects, (UNIT_OF_ELM, UNIT_OF_OAK), (LINT_OF_OAK, LINT_OF_ELM))

        # Assert
        self.assertEqual(
            actions,
            (
                FollowCheckRuns(project="oak", observed=(UNIT_OF_OAK,), never_started=(LINT_OF_OAK,)),
                FollowCheckRuns(project="elm", observed=(UNIT_OF_ELM,), never_started=(LINT_OF_ELM,)),
            ),
        )

    def test_should_follow_neither_a_paused_project_nor_one_on_no_forge(self):
        # Arrange
        projects = (create_project("oak", "github", "paused"), create_project("elm", "none", "active"))

        # Act
        actions = plan_check_runs_following(projects, (UNIT_OF_ELM, UNIT_OF_OAK), (LINT_OF_OAK, LINT_OF_ELM))

        # Assert
        self.assertEqual(actions, ())
