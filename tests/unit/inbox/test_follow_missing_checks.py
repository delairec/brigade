import tempfile
import unittest
from pathlib import Path

from brigade.forge_checks.never_started_check import NeverStartedCheck
from brigade.inbox.follow_missing_checks import follow_missing_checks
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.inbox.create_inbox_lines_reader import create_inbox_lines_reader
from tests.unit.inbox.map_statuses_by_fingerprint import map_statuses_by_fingerprint

LINT_ON_12 = NeverStartedCheck(project="oak", check="lint", place="pull request 12")
LINT_ON_13 = NeverStartedCheck(project="oak", check="lint", place="pull request 13")
WIKI_ON_12 = NeverStartedCheck(project="oak", check="wiki", place="pull request 12")
NO_BLOCKED_HEAD = ()


class FollowMissingChecksTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runtime = create_test_runtime(create_test_paths(Path(directory.name)))
        self.read_lines = create_inbox_lines_reader(self.runtime.paths.state_root)

    def _read_statuses(self) -> dict[str, str]:
        return map_statuses_by_fingerprint(self.runtime.paths.state_root, self.runtime.now)

    def test_should_record_one_signal_per_required_check_that_never_started_and_say_what_to_correct(self):
        # Act
        follow_missing_checks(self.runtime, "oak", (LINT_ON_12, LINT_ON_13))

        # Assert
        self.assertEqual(
            self.read_lines(),
            [
                {
                    "schema_version": 1,
                    "ts": "2026-10-19T09:00:00Z",
                    "event": "recorded",
                    "kind": "missing_check",
                    "project": "oak",
                    "fingerprint": "missing_check:oak:lint",
                    "evidence": {
                        "check": "lint",
                        "place": "pull request 12",
                        "reason": "the required check lint never started on pull request 12: correct the setting that"
                        " requires it on the forge, or the workflow that should run it",
                    },
                }
            ],
        )

    def test_should_record_no_other_signal_while_a_head_stays_blocked_on_the_check(self):
        # Arrange
        follow_missing_checks(self.runtime, "oak", (LINT_ON_12,))

        # Act
        follow_missing_checks(self.runtime, "oak", (LINT_ON_13,))

        # Assert
        self.assertEqual(len(self.read_lines()), 1)

    def test_should_dismiss_the_signal_of_the_check_no_head_is_blocked_on_any_more(self):
        # Arrange
        follow_missing_checks(self.runtime, "oak", (LINT_ON_12, WIKI_ON_12))

        # Act
        follow_missing_checks(self.runtime, "oak", (WIKI_ON_12,))

        # Assert
        self.assertEqual(
            self._read_statuses(), {"missing_check:oak:lint": "dismissed", "missing_check:oak:wiki": "new"}
        )

    def test_should_dismiss_once_and_leave_the_signals_of_another_project(self):
        # Arrange
        follow_missing_checks(self.runtime, "oak", (LINT_ON_12,))
        follow_missing_checks(self.runtime, "elm", (NeverStartedCheck(project="elm", check="unit", place="main"),))
        follow_missing_checks(self.runtime, "oak", NO_BLOCKED_HEAD)

        # Act
        follow_missing_checks(self.runtime, "oak", NO_BLOCKED_HEAD)

        # Assert
        self.assertEqual(len(self.read_lines()), 3)
        self.assertEqual(
            self._read_statuses(), {"missing_check:oak:lint": "dismissed", "missing_check:elm:unit": "new"}
        )

    def test_should_record_again_a_check_a_head_is_blocked_on_after_its_signal_was_settled(self):
        # Arrange
        follow_missing_checks(self.runtime, "oak", (LINT_ON_12,))
        follow_missing_checks(self.runtime, "oak", NO_BLOCKED_HEAD)

        # Act
        follow_missing_checks(self.runtime, "oak", (LINT_ON_13,))

        # Assert
        self.assertEqual(self._read_statuses(), {"missing_check:oak:lint": "new"})
