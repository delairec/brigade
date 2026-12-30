import unittest

from brigade.system.is_conclusion_outstanding import is_conclusion_outstanding


class IsConclusionOutstandingTest(unittest.TestCase):
    def test_should_take_a_pending_an_awaited_and_a_never_started_check_alone_as_outstanding(self):
        # Arrange
        rows = [
            ("pending", True),
            ("awaited", True),
            ("not_started", True),
            ("success", False),
            ("neutral", False),
            ("failure", False),
            ("cancelled", False),
        ]
        for conclusion, expected in rows:
            with self.subTest(conclusion=conclusion):
                # Act
                is_outstanding = is_conclusion_outstanding(conclusion)

                # Assert
                self.assertEqual(is_outstanding, expected)
