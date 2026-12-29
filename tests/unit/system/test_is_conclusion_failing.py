import unittest

from brigade.system.is_conclusion_failing import is_conclusion_failing


class IsConclusionFailingTest(unittest.TestCase):
    def test_should_take_a_failure_a_timeout_and_a_startup_failure_alone_as_failing(self):
        # Arrange
        rows = [
            ("failure", True),
            ("timed_out", True),
            ("startup_failure", True),
            ("success", False),
            ("neutral", False),
            ("skipped", False),
            ("cancelled", False),
            ("action_required", False),
            ("pending", False),
        ]
        for conclusion, expected in rows:
            with self.subTest(conclusion=conclusion):
                # Act
                is_failing = is_conclusion_failing(conclusion)

                # Assert
                self.assertEqual(is_failing, expected)
