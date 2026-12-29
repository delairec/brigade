import unittest

from brigade.ledger.is_same_error import is_same_error


class IsSameErrorTest(unittest.TestCase):
    def test_should_set_no_two_errors_apart_by_a_word_holding_a_digit(self):
        # Arrange
        for case, first, second, expected in [
            ("the same words", "fatal: already exists", "fatal: already exists", True),
            ("another sha", "head 0123abc moved", "head 9fe4d21 moved", True),
            ("another duration", "gh auth token timed out after 10s", "gh auth token timed out after 12.5s", True),
            ("another run id", "run 20261019T090000Z-a1b2c3 died", "run 20261020T111500Z-ff0011 died", True),
            ("another spacing", "HTTP  502\nbad gateway", "HTTP 503 bad gateway", True),
            ("another word", "fatal: already exists", "fatal: not found", False),
            ("another order", "exists already", "already exists", False),
            ("a word more", "timed out", "timed out twice", False),
            ("a number for a word", "timed out after 10", "timed out after long", False),
        ]:
            with self.subTest(case):
                # Act
                same = is_same_error(first, second)

                # Assert
                self.assertEqual(same, expected)
