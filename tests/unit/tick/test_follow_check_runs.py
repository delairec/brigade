import tempfile
import unittest
from pathlib import Path

from brigade.corpus.read_entities import EntityField
from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.tick.actions import FollowCheckRuns
from brigade.tick.follow_check_runs import follow_check_runs
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_observed_check_run import create_observed_check_run
from tests.unit.forge_checks.create_project_forge import create_project_forge
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge
from tests.unit.inbox.map_statuses_by_fingerprint import map_statuses_by_fingerprint

FAILED_UNIT = create_observed_check_run("unit", "failure")
FAILED_PREVIEW = create_observed_check_run("preview", "failure")
FAILED_PREVIEW_IN_ANOTHER_SUITE = create_observed_check_run("preview", "failure", completed_at="2026-10-19T08:05:00Z")
TIMED_OUT_PREVIEW_ON_THE_MILESTONE = create_observed_check_run(
    "preview", "timed_out", pull_request=None, branch="integration/carts", base=None
)
CANCELLED_PREVIEW = create_observed_check_run("preview", "cancelled")
NO_CHECK_RUN = ()
NO_BLOCKED_HEAD = ()
NO_REQUIRED_CHECK: dict = {}
ONLY_OPTIONAL_CHECKS = EntityField(name="COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED", value="false")
WARNING = (
    "oak: main requires no check on the forge, so every check run counts; set the required checks of main on the"
    " forge, or COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false on @PROJECT.oak"
)


class FollowCheckRunsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runtime = create_test_runtime(create_test_paths(Path(directory.name)))

    def _read_statuses(self) -> dict[str, str]:
        return map_statuses_by_fingerprint(self.runtime.paths.state_root, self.runtime.now)

    def test_should_write_one_line_per_optional_check_that_failed_on_a_pull_request_or_a_branch(self):
        # Arrange
        access = create_project_forge(create_required_checks_forge({"main": ["unit"]}))
        observed = (
            FAILED_UNIT,
            FAILED_PREVIEW,
            FAILED_PREVIEW_IN_ANOTHER_SUITE,
            TIMED_OUT_PREVIEW_ON_THE_MILESTONE,
            CANCELLED_PREVIEW,
        )

        # Act
        lines = follow_check_runs(self.runtime, access, FollowCheckRuns("oak", observed, NO_BLOCKED_HEAD))

        # Assert
        self.assertEqual(
            lines,
            (
                "oak: the optional check preview concluded failure on pull request 12",
                "oak: the optional check preview concluded timed_out on integration/carts",
            ),
        )
        self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": "new"})

    def test_should_read_a_check_of_a_pull_request_by_the_list_of_its_base(self):
        # Arrange
        access = create_project_forge(
            create_required_checks_forge({"main": ["unit"], "integration/carts": ["preview"]})
        )

        # Act
        lines = follow_check_runs(
            self.runtime, access, FollowCheckRuns("oak", (FAILED_UNIT, FAILED_PREVIEW), NO_BLOCKED_HEAD)
        )

        # Assert
        self.assertEqual(lines, ("oak: the optional check unit concluded failure on pull request 12",))

    def test_should_read_a_check_of_a_branch_with_no_pull_request_by_the_list_of_that_branch(self):
        # Arrange
        access = create_project_forge(
            create_required_checks_forge({"main": ["unit"], "integration/carts": ["preview"]})
        )
        observed = (TIMED_OUT_PREVIEW_ON_THE_MILESTONE,)

        # Act
        lines = follow_check_runs(self.runtime, access, FollowCheckRuns("oak", observed, NO_BLOCKED_HEAD))

        # Assert
        self.assertEqual(lines, ())

    def test_should_warn_where_the_main_branch_requires_no_check_and_every_check_run_counts_alone(self):
        for case, required, fields, expected in [
            ("the field absent", NO_REQUIRED_CHECK, (), (WARNING,)),
            ("every check run optional", NO_REQUIRED_CHECK, (ONLY_OPTIONAL_CHECKS,), ()),
            ("a check required", {"main": ["unit"]}, (), ()),
        ]:
            with self.subTest(case=case):
                # Arrange
                access = create_project_forge(create_required_checks_forge(required), *fields)

                # Act
                lines = follow_check_runs(self.runtime, access, FollowCheckRuns("oak", NO_CHECK_RUN, NO_BLOCKED_HEAD))

                # Assert
                self.assertEqual(lines, expected)

    def test_should_signal_the_required_check_that_never_started(self):
        # Arrange
        access = create_project_forge(create_required_checks_forge({"main": ["unit"]}))
        never_started = (NeverStartedCheck(project="oak", check="unit", place="pull request 12"),)

        # Act
        follow_check_runs(self.runtime, access, FollowCheckRuns("oak", NO_CHECK_RUN, never_started))

        # Assert
        self.assertEqual(self._read_statuses(), {"missing_check:oak:unit": "new"})
