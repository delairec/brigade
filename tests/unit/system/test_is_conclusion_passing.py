import unittest

from brigade.system.is_conclusion_passing import is_conclusion_passing


class IsConclusionPassingTest(unittest.TestCase):
    def test_should_take_a_success_a_neutral_and_a_skipped_check_alone_as_passing(self):
        # Arrange
        rows = [
            ("success", True),
            ("neutral", True),
            ("skipped", True),
            ("failure", False),
            ("cancelled", False),
            ("action_required", False),
            ("pending", False),
            ("awaited", False),
            ("not_started", False),
        ]
        for conclusion, expected in rows:
            with self.subTest(conclusion=conclusion):
                # Act
                is_passing = is_conclusion_passing(conclusion)

                # Assert
                self.assertEqual(is_passing, expected)
