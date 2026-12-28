import unittest

from brigade.tick.find_moved_ref import find_moved_ref


class FindMovedRefTest(unittest.TestCase):
    def test_should_name_the_first_ref_that_differs_from_the_one_kept(self):
        # Arrange
        kept = {"shop": {"main": "0123abc", "fix/S3-task": None}}
        for name, heads, expected in [
            ("nothing moved", {"shop": {"main": "0123abc", "wip": "7654321"}}, None),
            ("moved", {"shop": {"main": "fedcba9"}}, "main of shop moved"),
            ("appeared", {"shop": {"main": "0123abc", "fix/S3-task": "7654321"}}, "fix/S3-task of shop appeared"),
            ("gone", {"shop": {}}, "main of shop is gone"),
            ("a project not read", {}, None),
            ("a project never followed", {"depot": {"main": "7654321"}}, None),
        ]:
            with self.subTest(name):
                # Act
                moved = find_moved_ref(kept, heads)

                # Assert
                self.assertEqual(moved, expected)
