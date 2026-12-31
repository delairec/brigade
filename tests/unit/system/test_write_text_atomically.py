import tempfile
import unittest
from pathlib import Path

from brigade.system.write_text_atomically import write_text_atomically
from tests.list_entry_names import list_entry_names

UNENCODABLE_TEXT = "\udc80"


class TargetReadingTheModeOfTheStagedFileDouble:
    def __init__(self, path: Path):
        self.path = path
        self.parent = path.parent
        self.name = path.name
        self.modes = []

    def __fspath__(self) -> str:
        self.modes.extend(entry.stat().st_mode & 0o777 for entry in self.parent.iterdir())
        return str(self.path)


class WriteTextAtomicallyTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.state = Path(self.root.name) / "state"
        self.path = self.state / "pid"

    def test_should_create_the_directory_and_write_the_text(self):
        # Act
        write_text_atomically(self.path, "4242\n")

        # Assert
        self.assertEqual(self.path.read_text(encoding="utf-8"), "4242\n")

    def test_should_replace_the_previous_text(self):
        # Arrange
        write_text_atomically(self.path, "4242\n")

        # Act
        write_text_atomically(self.path, "4343\n")

        # Assert
        self.assertEqual(self.path.read_text(encoding="utf-8"), "4343\n")

    def test_should_keep_the_previous_text_whole_when_the_new_one_cannot_be_written(self):
        # Arrange
        write_text_atomically(self.path, "4242\n")

        # Act
        with self.assertRaises(UnicodeEncodeError):
            write_text_atomically(self.path, UNENCODABLE_TEXT)

        # Assert
        self.assertEqual(self.path.read_text(encoding="utf-8"), "4242\n")
        self.assertEqual(list_entry_names(self.state), ["pid"])

    def test_should_keep_the_file_to_its_owner(self):
        # Act
        write_text_atomically(self.path, "4242\n")

        # Assert
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_should_give_the_file_the_mode_asked_before_it_is_put_in_place(self):
        # Arrange
        target = TargetReadingTheModeOfTheStagedFileDouble(self.path)

        # Act
        write_text_atomically(target, "#!/bin/sh\n", mode=0o755)

        # Assert
        self.assertEqual(target.modes[0], 0o755)
