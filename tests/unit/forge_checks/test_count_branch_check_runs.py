import unittest

from brigade.corpus.read_entities import EntityField
from brigade.forge_checks.count_branch_check_runs import count_branch_check_runs
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_project_forge import create_project_forge
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge
from tests.unit.forge_double import ForgeDouble

NO_JOB_RUNNING = {"schema_version": 1, "running": False}
NO_REQUIRED_CHECK: dict = {}
OPEN_MILESTONE = {
    "number": 12,
    "branch": "integration/carts",
    "base": "main",
    "head": "0123abc",
    "updated_at": "2026-10-19T08:00:00Z",
}
PULL_REQUEST_OF_ANOTHER_BRANCH = {
    "number": 13,
    "branch": "docs/readme",
    "base": "main",
    "head": "89abcde",
    "updated_at": "2026-10-19T08:00:00Z",
}


def create_check_run(name: str, conclusion: str, pull_request: int | None = None) -> dict:
    return {
        "pull_request": pull_request,
        "branch": "integration/carts",
        "head": "0123abc",
        "name": name,
        "conclusion": conclusion,
    }


def create_forge(required_by_branch: dict, check_runs: list[dict], pull_requests: list[dict]) -> ForgeDouble:
    return create_required_checks_forge(
        required_by_branch,
        list_check_runs={"schema_version": 1, "check_runs": check_runs, "pull_requests": pull_requests},
        read_running_jobs=NO_JOB_RUNNING,
    )


class CountBranchCheckRunsTest(unittest.TestCase):
    def test_should_count_the_required_check_runs_of_a_branch_with_no_pull_request(self):
        # Arrange
        no_pull_request: list[dict] = []
        check_runs = [create_check_run("unit", "success"), create_check_run("preview", "failure")]
        access = create_project_forge(create_forge({"main": ["unit"]}, check_runs, no_pull_request))

        # Act
        counted = count_branch_check_runs(access, "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(
            counted,
            [
                {
                    "pull_request": None,
                    "branch": "integration/carts",
                    "head": "0123abc",
                    "name": "unit",
                    "conclusion": "success",
                }
            ],
        )

    def test_should_count_no_check_run_of_a_branch_with_no_pull_request_a_required_check_did_not_run_on(self):
        # Arrange
        check_runs = [create_check_run("unit", "success")]
        access = create_project_forge(
            create_forge({"main": ["unit", "lint"]}, check_runs, [PULL_REQUEST_OF_ANOTHER_BRANCH])
        )

        # Act
        counted = count_branch_check_runs(access, "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(counted, [])

    def test_should_tell_the_required_check_that_never_started_on_the_pull_request_of_the_branch(self):
        # Arrange
        no_check_run: list[dict] = []
        access = create_project_forge(create_forge({"main": ["unit"]}, no_check_run, [OPEN_MILESTONE]))

        # Act
        counted = count_branch_check_runs(access, "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(counted, [{"name": "unit", "conclusion": "not_started", "head": "0123abc"}])

    def test_should_count_once_the_check_runs_of_a_commit_that_heads_the_branch_and_its_pull_request(self):
        # Arrange
        check_runs = [
            create_check_run("unit", "success", pull_request=12),
            create_check_run("unit", "success"),
        ]
        access = create_project_forge(create_forge({"main": ["unit"]}, check_runs, [OPEN_MILESTONE]))

        # Act
        counted = count_branch_check_runs(access, "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(
            counted,
            [
                {
                    "pull_request": 12,
                    "branch": "integration/carts",
                    "head": "0123abc",
                    "name": "unit",
                    "conclusion": "success",
                }
            ],
        )

    def test_should_leave_out_the_check_runs_of_another_branch(self):
        # Arrange
        no_pull_request: list[dict] = []
        check_runs = [{**create_check_run("unit", "failure"), "branch": "docs/readme"}]
        access = create_project_forge(create_forge({"main": ["unit"]}, check_runs, no_pull_request))

        # Act
        counted = count_branch_check_runs(access, "integration/carts", create_test_runtime())

        # Assert
        self.assertEqual(counted, [])

    def test_should_count_no_check_run_where_the_main_branch_requires_none_and_every_run_is_neutral_or_optional(self):
        for conclusion, fields in [
            ("neutral", ()),
            ("failure", (EntityField(name="COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED", value="false"),)),
        ]:
            with self.subTest(conclusion=conclusion):
                # Arrange
                no_pull_request: list[dict] = []
                forge = create_forge(NO_REQUIRED_CHECK, [create_check_run("unit", conclusion)], no_pull_request)

                # Act
                counted = count_branch_check_runs(
                    create_project_forge(forge, *fields), "integration/carts", create_test_runtime()
                )

                # Assert
                self.assertEqual(counted, [])
