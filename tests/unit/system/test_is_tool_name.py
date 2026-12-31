import unittest

from brigade.system.is_tool_name import is_tool_name


class IsToolNameTest(unittest.TestCase):
    def test_should_accept_the_name_a_program_is_looked_up_by(self):
        # Arrange
        rows = ["node", "python3.11", "brigade-client-codex", "g++"]
        for name in rows:
            with self.subTest(name=name):
                # Act
                accepted = is_tool_name(name)

                # Assert
                self.assertTrue(accepted)

    def test_should_refuse_what_names_no_file_of_a_directory(self):
        # Arrange
        rows = ["", ".", "..", "bin/node", "no\nde", "-node"]
        for name in rows:
            with self.subTest(name=name):
                # Act
                accepted = is_tool_name(name)

                # Assert
                self.assertFalse(accepted)
