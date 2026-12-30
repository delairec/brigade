import unittest

from brigade.forge_checks.check_rules import CheckRules
from brigade.forge_checks.sort_check_runs import SortedCheckRuns, sort_check_runs

UNIT_PASSED = {"name": "unit", "conclusion": "success"}
LINT_NEUTRAL = {"name": "lint", "conclusion": "neutral"}
PREVIEW_FAILED = {"name": "preview", "conclusion": "failure"}
PAGES_NEUTRAL = {"name": "pages", "conclusion": "neutral"}
PAGES_SKIPPED = {"name": "pages", "conclusion": "skipped"}
NO_NAMED_CHECK = ()


class SortCheckRunsTest(unittest.TestCase):
    def test_should_set_the_required_check_runs_apart_from_the_optional_ones_whatever_they_concluded(self):
        # Arrange
        rules = CheckRules(required=("unit", "lint"), counts_every_run=False)

        # Act
        sorted_runs = sort_check_runs([UNIT_PASSED, PREVIEW_FAILED, LINT_NEUTRAL, PAGES_NEUTRAL], rules)

        # Assert
        self.assertEqual(
            sorted_runs,
            SortedCheckRuns(
                required=({"name": "unit", "conclusion": "success"}, {"name": "lint", "conclusion": "neutral"}),
                optional=({"name": "preview", "conclusion": "failure"}, {"name": "pages", "conclusion": "neutral"}),
                missing=(),
            ),
        )

    def test_should_name_the_required_checks_that_did_not_run(self):
        # Arrange
        rules = CheckRules(required=("unit", "lint", "build"), counts_every_run=False)

        # Act
        sorted_runs = sort_check_runs([UNIT_PASSED], rules)

        # Assert
        self.assertEqual(sorted_runs.missing, ("lint", "build"))

    def test_should_count_every_run_but_the_neutral_and_skipped_ones(self):
        # Arrange
        rules = CheckRules(required=NO_NAMED_CHECK, counts_every_run=True)

        # Act
        sorted_runs = sort_check_runs([UNIT_PASSED, PAGES_NEUTRAL, PREVIEW_FAILED, PAGES_SKIPPED], rules)

        # Assert
        self.assertEqual(
            sorted_runs,
            SortedCheckRuns(
                required=({"name": "unit", "conclusion": "success"}, {"name": "preview", "conclusion": "failure"}),
                optional=({"name": "pages", "conclusion": "neutral"}, {"name": "pages", "conclusion": "skipped"}),
                missing=(),
            ),
        )

    def test_should_read_every_run_as_optional_where_none_counts(self):
        # Arrange
        rules = CheckRules(required=NO_NAMED_CHECK, counts_every_run=False)

        # Act
        sorted_runs = sort_check_runs([UNIT_PASSED, PREVIEW_FAILED], rules)

        # Assert
        self.assertEqual(
            sorted_runs,
            SortedCheckRuns(
                required=(),
                optional=({"name": "unit", "conclusion": "success"}, {"name": "preview", "conclusion": "failure"}),
                missing=(),
            ),
        )
