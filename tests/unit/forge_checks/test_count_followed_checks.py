import unittest
from datetime import UTC, datetime

from brigade.forge_checks.count_followed_checks import count_followed_checks
from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_project_forge import create_project_forge
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge


def create_followed_pull_request(state: str) -> PullRequestFacts:
    return PullRequestFacts(
        number=12,
        state=state,
        checks=(
            CheckConclusion(name="unit", conclusion="success"),
            CheckConclusion(name="preview", conclusion="failure"),
        ),
        review=None,
        behind=False,
        head="0123abc",
        base="integration/carts",
        updated_at=datetime(2026, 10, 19, 8, 0, tzinfo=UTC),
    )


class CountFollowedChecksTest(unittest.TestCase):
    def setUp(self):
        self.forge = create_required_checks_forge(
            {"main": ["unit"], "integration/carts": ["unit", "lint"]},
            read_running_jobs={"schema_version": 1, "running": False},
        )

    def test_should_keep_the_checks_the_base_of_an_open_pull_request_requires_and_tell_the_missing_one(self):
        # Act
        counted = count_followed_checks(
            create_project_forge(self.forge), create_followed_pull_request("open"), create_test_runtime()
        )

        # Assert
        self.assertEqual(
            counted.checks,
            (
                CheckConclusion(name="unit", conclusion="success"),
                CheckConclusion(name="lint", conclusion="not_started"),
            ),
        )

    def test_should_ask_nothing_of_the_forge_for_a_pull_request_no_longer_open(self):
        # Arrange
        merged = create_followed_pull_request("merged")

        # Act
        counted = count_followed_checks(create_project_forge(self.forge), merged, create_test_runtime())

        # Assert
        self.assertEqual(counted, merged)
        self.assertEqual(self.forge.list_operations(), [])
