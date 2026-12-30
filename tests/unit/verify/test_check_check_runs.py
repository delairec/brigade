import unittest

from brigade.verify.check_check_runs import check_check_runs


class CheckCheckRunsTest(unittest.TestCase):
    def test_should_fail_on_each_check_run_that_does_not_pass(self):
        # Arrange
        check_runs = [
            {"name": "unit", "conclusion": "success"},
            {"name": "lint", "conclusion": "failure"},
            {"name": "coverage", "conclusion": "pending"},
            {"name": "wiki", "conclusion": "skipped"},
            {"name": "code-scanning", "conclusion": "neutral"},
            {"name": "release", "conclusion": "not_started"},
        ]

        # Act
        check = check_check_runs(check_runs)

        # Assert
        self.assertEqual(
            check,
            {
                "name": "checks",
                "result": "fail",
                "findings": ["lint: failure", "coverage: pending", "release: not_started"],
            },
        )
