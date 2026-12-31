import tempfile
import unittest
from pathlib import Path

from brigade.system.list_registered_tools import list_registered_tools
from brigade.system.registered_tool import RegisteredTool
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths
from tests.unit.write_machine_configuration import write_machine_configuration


class ListRegisteredToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root)

    def test_should_tell_the_tools_whose_path_is_an_executable_file_from_the_others(self):
        # Arrange
        create_executable(self.root / "opt" / "node")
        (self.root / "opt" / "notes").write_text("no program", encoding="utf-8")
        write_machine_configuration(
            self.paths,
            f'[tools]\nnode = "{self.root}/opt/node"\nnotes = "{self.root}/opt/notes"\nnpm = "{self.root}/opt/npm"\n',
        )

        # Act
        tools = list_registered_tools(self.paths)

        # Assert
        self.assertEqual(
            tools,
            (
                RegisteredTool(name="node", path=f"{self.root}/opt/node", found=True),
                RegisteredTool(name="notes", path=f"{self.root}/opt/notes", found=False),
                RegisteredTool(name="npm", path=f"{self.root}/opt/npm", found=False),
            ),
        )
