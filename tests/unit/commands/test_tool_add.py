import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from brigade.commands.tool_add import COMMAND
from brigade.errors import BrigadeError
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.write_machine_configuration import write_machine_configuration

NO_PATH = None


class ToolAddTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root, executable_search_path=f"{self.root}/state/tools:{self.root}/bin")
        self.runtime = create_test_runtime(self.paths)
        self.configuration = write_machine_configuration(self.paths, "# mine\n[tools]\n")
        create_executable(self.root / "opt" / "node")

    def test_should_register_the_tool_at_the_path_given(self):
        # Act
        document = COMMAND.run(Namespace(name="node", path=f"{self.root}/opt/node"), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "name": "node", "path": f"{self.root}/opt/node"})
        self.assertEqual(
            self.configuration.read_text(encoding="utf-8"), f'# mine\n[tools]\nnode = "{self.root}/opt/node"\n'
        )

    def test_should_register_a_path_relative_to_the_calling_directory_as_an_absolute_one(self):
        # Arrange
        relative = Path(f"{self.root}/opt/node").relative_to("/")
        up_to_the_root = "../" * (len(Path.cwd().parts) - 1)

        # Act
        document = COMMAND.run(Namespace(name="node", path=f"{up_to_the_root}{relative}"), self.runtime)

        # Assert
        self.assertEqual(document["path"], f"{self.root}/opt/node")

    def test_should_register_without_a_path_the_one_the_path_of_the_terminal_finds(self):
        # Arrange
        create_executable(self.root / "bin" / "node")
        self.paths.tool_directory.mkdir(parents=True)
        (self.paths.tool_directory / "node").symlink_to(self.root / "opt" / "node")

        # Act
        document = COMMAND.run(Namespace(name="node", path=NO_PATH), self.runtime)

        # Assert
        self.assertEqual(document["path"], f"{self.root}/bin/node")

    def test_should_register_as_an_absolute_path_what_a_relative_entry_of_the_path_finds(self):
        # Arrange
        up_to_the_root = "../" * (len(Path.cwd().parts) - 1)
        relative_entry = f"{up_to_the_root}{(self.root / 'opt').relative_to('/')}"
        paths = create_test_paths(self.root, executable_search_path=relative_entry)

        # Act
        document = COMMAND.run(Namespace(name="node", path=NO_PATH), create_test_runtime(paths))

        # Assert
        self.assertEqual(document["path"], f"{self.root}/opt/node")

    def test_should_refuse_what_names_no_executable_file_and_leave_the_configuration_as_it_is(self):
        # Arrange
        (self.root / "opt" / "notes").write_text("no program", encoding="utf-8")
        rows = [
            ("node", f"{self.root}/opt/gone", f"{self.root}/opt/gone is no executable file"),
            ("node", f"{self.root}/opt/notes", f"{self.root}/opt/notes is no executable file"),
            ("node", f"{self.root}/opt", f"{self.root}/opt is no executable file"),
            ("npm", NO_PATH, "npm is found nowhere on the PATH: give its path"),
            (
                "bin/node",
                f"{self.root}/opt/node",
                "bin/node names no program: a name holds no / and opens on no -",
            ),
        ]
        for name, path, expected_error in rows:
            with self.subTest(expected_error=expected_error):
                # Act
                with self.assertRaises(BrigadeError) as raised:
                    COMMAND.run(Namespace(name=name, path=path), self.runtime)

                # Assert
                self.assertEqual(str(raised.exception), expected_error)
                self.assertEqual(self.configuration.read_text(encoding="utf-8"), "# mine\n[tools]\n")

    def test_should_say_which_path_the_name_now_stands_for(self):
        # Act
        text = COMMAND.render_text({"schema_version": 1, "name": "node", "path": "/opt/node"})

        # Assert
        self.assertEqual(text, "registered node at /opt/node")

    def test_should_wake_a_sleeping_tick(self):
        # Act
        wake = COMMAND.wake

        # Assert
        self.assertEqual(wake, "once_run")
