import tempfile
import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.recipes.read_recipe_files import read_recipe_files


class ReadRecipeFilesTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.recipes = Path(directory.name)

    def test_should_refuse_a_file_that_is_no_toml_naming_it(self):
        # Arrange
        rows = [
            ("a list left open", b"steps = [", "Invalid value"),
            ("a text that is not UTF-8", b'name = "\xff"', "'utf-8' codec can't decode byte 0xff"),
        ]
        for case, content, reason in rows:
            with self.subTest(case=case):
                (self.recipes / "review.toml").write_bytes(content)

                # Act
                with self.assertRaises(BrigadeError) as refusal:
                    read_recipe_files(self.recipes, "project")

                # Assert
                self.assertIn(f"{self.recipes / 'review.toml'}: is not TOML: {reason}", str(refusal.exception))

    def test_should_refuse_an_entry_that_cannot_be_read_naming_it(self):
        # Arrange
        (self.recipes / "review.toml").mkdir()

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            read_recipe_files(self.recipes, "project")

        # Assert
        self.assertEqual(str(refusal.exception), f"{self.recipes / 'review.toml'}: cannot be read: Is a directory")
