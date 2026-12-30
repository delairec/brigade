import unittest
from datetime import UTC, datetime

from brigade.forge_checks.count_pull_request_checks import PullRequestHead, count_pull_request_checks
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_project_forge import create_project_forge
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge

A_MINUTE_AGO = datetime(2026, 10, 19, 8, 59, tzinfo=UTC)
JUST_NOW = datetime(2026, 10, 19, 8, 59, 1, tzinfo=UTC)
UNIT_PASSED = {"name": "unit", "conclusion": "success"}
PREVIEW_FAILED = {"name": "preview", "conclusion": "failure"}
JOBS_RUNNING = {"schema_version": 1, "running": True}
NO_JOB_RUNNING = {"schema_version": 1, "running": False}
STATES_OF_A_MISSING_CHECK = [
    ("jobs of the commit are running", A_MINUTE_AGO, JOBS_RUNNING, "awaited"),
    ("no job of the commit is running", A_MINUTE_AGO, NO_JOB_RUNNING, "not_started"),
    ("the forge had no minute to create it", JUST_NOW, NO_JOB_RUNNING, "awaited"),
]


def create_head(updated_at: datetime) -> PullRequestHead:
    return PullRequestHead(base="integration/carts", commit="0123abc", updated_at=updated_at)


class CountPullRequestChecksTest(unittest.TestCase):
    def test_should_count_the_check_runs_the_base_requires_and_no_optional_one(self):
        # Arrange
        access = create_project_forge(
            create_required_checks_forge({"main": ["unit", "lint"], "integration/carts": ["unit"]})
        )

        # Act
        counted = count_pull_request_checks(
            access, create_head(A_MINUTE_AGO), [UNIT_PASSED, PREVIEW_FAILED], create_test_runtime()
        )

        # Assert
        self.assertEqual(counted, [{"name": "unit", "conclusion": "success"}])

    def test_should_tell_a_required_check_that_did_not_run_awaited_or_never_started(self):
        for case, updated_at, running_jobs, expected_conclusion in STATES_OF_A_MISSING_CHECK:
            with self.subTest(case=case):
                # Arrange
                access = create_project_forge(
                    create_required_checks_forge({"main": ["unit", "lint"]}, read_running_jobs=running_jobs)
                )

                # Act
                counted = count_pull_request_checks(
                    access, create_head(updated_at), [UNIT_PASSED], create_test_runtime()
                )

                # Assert
                self.assertEqual(
                    counted,
                    [
                        {"name": "unit", "conclusion": "success"},
                        {"name": "lint", "conclusion": expected_conclusion, "head": "0123abc"},
                    ],
                )

    def test_should_tell_every_required_check_never_started_on_a_commit_none_of_them_ran_on(self):
        # Arrange
        access = create_project_forge(
            create_required_checks_forge({"main": ["unit", "lint"]}, read_running_jobs=NO_JOB_RUNNING)
        )

        # Act
        counted = count_pull_request_checks(access, create_head(A_MINUTE_AGO), [PREVIEW_FAILED], create_test_runtime())

        # Assert
        self.assertEqual(
            counted,
            [
                {"name": "unit", "conclusion": "not_started", "head": "0123abc"},
                {"name": "lint", "conclusion": "not_started", "head": "0123abc"},
            ],
        )
