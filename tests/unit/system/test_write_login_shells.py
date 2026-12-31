import tempfile
import unittest
from pathlib import Path

from brigade.system.write_login_shells import write_login_shells
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths


class WriteLoginShellsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        create_executable(self.root / "bin" / "zsh")
        self.paths = create_test_paths(
            self.root, executable_search_path=f"{self.root}/state/tools:{self.root}/state/shells:{self.root}/bin"
        )

    def test_should_write_an_executable_for_each_shell_of_the_path_and_no_other(self):
        # Act
        write_login_shells(self.paths)

        # Assert
        (written,) = self.paths.shell_directory.iterdir()
        self.assertEqual(written.name, "zsh")
        self.assertEqual(written.stat().st_mode & 0o777, 0o755)

    def test_should_run_the_shell_of_the_path_and_never_itself_once_written(self):
        # Arrange
        write_login_shells(self.paths)

        # Act
        write_login_shells(self.paths)

        # Assert
        self.assertIn(f"exec {self.root}/bin/zsh -lc", (self.paths.shell_directory / "zsh").read_text(encoding="utf-8"))

    def test_should_run_the_shell_of_the_path_once_the_registered_one_is_gone(self):
        # Arrange
        self.paths.tool_directory.mkdir(parents=True)
        (self.paths.tool_directory / "zsh").symlink_to("/nonexistent/zsh")

        # Act
        write_login_shells(self.paths)

        # Assert
        self.assertIn(f"exec {self.root}/bin/zsh -lc", (self.paths.shell_directory / "zsh").read_text(encoding="utf-8"))

    def test_should_leave_a_shell_that_already_stands_as_it_is(self):
        # Arrange
        write_login_shells(self.paths)
        standing = self.paths.shell_directory / "zsh"
        inode = standing.stat().st_ino

        # Act
        write_login_shells(self.paths)

        # Assert
        self.assertEqual(standing.stat().st_ino, inode)

    def test_should_follow_a_shell_found_at_another_place_of_the_path(self):
        # Arrange
        write_login_shells(self.paths)
        create_executable(self.root / "opt" / "zsh")
        moved = create_test_paths(self.root, executable_search_path=f"{self.root}/opt:{self.root}/bin")

        # Act
        write_login_shells(moved)

        # Assert
        self.assertIn(f"exec {self.root}/opt/zsh -lc", (self.paths.shell_directory / "zsh").read_text(encoding="utf-8"))

    def test_should_remove_a_shell_the_path_holds_no_more(self):
        # Arrange
        write_login_shells(self.paths)
        (self.root / "bin" / "zsh").unlink()

        # Act
        write_login_shells(self.paths)

        # Assert
        self.assertEqual(list(self.paths.shell_directory.iterdir()), [])
