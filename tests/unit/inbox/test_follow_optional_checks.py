import dataclasses
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.inbox.dismiss_signal import dismiss_signal
from brigade.inbox.follow_optional_checks import follow_optional_checks
from brigade.inbox.read_inbox import read_inbox
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_observed_check_run import create_observed_check_run
from tests.unit.inbox.create_inbox_lines_reader import create_inbox_lines_reader
from tests.unit.inbox.map_statuses_by_fingerprint import map_statuses_by_fingerprint

FAILED = create_observed_check_run("preview", "failure")
FAILED_AGAIN_ELSEWHERE = create_observed_check_run(
    "preview", "timed_out", pull_request=13, head="89abcde", completed_at="2026-10-19T08:10:00Z"
)
PASSED_AFTER_BOTH = create_observed_check_run(
    "preview", "success", pull_request=14, head="fedcba9", completed_at="2026-10-19T08:20:00Z"
)
PASSED_BEFORE = create_observed_check_run(
    "preview", "success", pull_request=11, head="7654321", completed_at="2026-10-19T07:00:00Z"
)
FAILED_THE_DAY_AFTER = create_observed_check_run("preview", "failure", completed_at="2026-10-20T08:00:00Z")
FAILED_AT_AN_UNKNOWN_TIME = create_observed_check_run("preview", "failure", completed_at=None)
SKIPPED_LAST = create_observed_check_run("preview", "skipped", completed_at="2026-10-19T08:50:00Z")
NO_FAILURE = ()


class FollowOptionalChecksTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runtime = create_test_runtime(create_test_paths(Path(directory.name)))
        self.read_lines = create_inbox_lines_reader(self.runtime.paths.state_root)

    def _read_statuses(self) -> dict[str, str]:
        return map_statuses_by_fingerprint(self.runtime.paths.state_root, self.runtime.now)

    def test_should_record_the_first_failure_of_an_optional_check_with_where_it_failed(self):
        # Act
        follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))

        # Assert
        self.assertEqual(
            self.read_lines(),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "recorded",
                    "kind": "optional_check",
                    "project": "oak",
                    "fingerprint": "optional_check:oak:preview",
                    "evidence": {
                        "check": "preview",
                        "conclusion": "failure",
                        "pull_request": 12,
                        "branch": "feature/B7-tides",
                        "head": "0123abc",
                    },
                }
            ],
        )

    def test_should_record_no_other_signal_of_a_later_failure_on_another_commit(self):
        # Arrange
        follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))
        both = (FAILED, FAILED_AGAIN_ELSEWHERE)

        # Act
        follow_optional_checks(self.runtime, "oak", both, both)

        # Assert
        self.assertEqual(len(self.read_lines()), 1)

    def test_should_dismiss_the_signal_once_the_last_run_of_the_check_succeeded(self):
        for case, observed, failures, expected in [
            ("a success after the failure", (FAILED, PASSED_AFTER_BOTH), (FAILED,), "dismissed"),
            ("a success before the failure", (PASSED_BEFORE, FAILED), (FAILED,), "new"),
            ("no run read", (), NO_FAILURE, "new"),
            ("a run skipped last", (FAILED, SKIPPED_LAST), (FAILED,), "new"),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))

                # Act
                follow_optional_checks(self.runtime, "oak", observed, failures)

                # Assert
                self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": expected})

    def test_should_record_again_after_a_success_a_later_failure_alone(self):
        for case, failure, expected in [
            ("the failure read before the success", FAILED, "dismissed"),
            ("a failure after the success", FAILED_THE_DAY_AFTER, "new"),
            ("a failure at an unknown time", FAILED_AT_AN_UNKNOWN_TIME, "new"),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.setUp()
                follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))
                follow_optional_checks(self.runtime, "oak", (PASSED_AFTER_BOTH,), NO_FAILURE)
                a_day_later = dataclasses.replace(self.runtime, now=datetime(2026, 10, 20, 9, 0, tzinfo=UTC))

                # Act
                follow_optional_checks(a_day_later, "oak", (failure,), (failure,))

                # Assert
                self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": expected})

    def test_should_settle_once_a_check_that_keeps_succeeding(self):
        # Arrange
        follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))
        follow_optional_checks(self.runtime, "oak", (PASSED_AFTER_BOTH,), NO_FAILURE)

        # Act
        follow_optional_checks(self.runtime, "oak", (PASSED_AFTER_BOTH,), NO_FAILURE)

        # Assert
        self.assertEqual(len(self.read_lines()), 2)

    def test_should_leave_dismissed_a_signal_the_user_dismissed_while_the_check_keeps_failing(self):
        # Arrange
        follow_optional_checks(self.runtime, "oak", (FAILED,), (FAILED,))
        [signal] = read_inbox(self.runtime.paths.state_root, self.runtime.now)
        dismiss_signal(self.runtime.paths, self.runtime.now, signal)

        # Act
        follow_optional_checks(self.runtime, "oak", (FAILED, FAILED_AGAIN_ELSEWHERE), (FAILED, FAILED_AGAIN_ELSEWHERE))

        # Assert
        self.assertEqual(self._read_statuses(), {"optional_check:oak:preview": "dismissed"})

    def test_should_record_nothing_for_a_check_that_never_failed(self):
        # Act
        follow_optional_checks(self.runtime, "oak", (PASSED_BEFORE,), NO_FAILURE)

        # Assert
        self.assertEqual(self.read_lines(), [])
