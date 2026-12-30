import tempfile
import unittest
from pathlib import Path

from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.list_linked_tools import list_linked_tools
from brigade.system.registered_tool import RegisteredTool
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths


class ListLinkedToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root)

    def test_should_list_by_name_each_tool_a_process_of_brigade_finds_first_and_whether_its_path_is_found(self):
        # Arrange
        create_executable(self.root / "opt" / "npm")
        link_registered_tools(
            self.paths, {"node": f"{self.root}/opt/node", "npm": f"{self.root}/opt/npm", "bun": f"{self.root}/opt/bun"}
        )

        # Act
        tools = list_linked_tools(self.paths)

        # Assert
        self.assertEqual(
            tools,
            (
                RegisteredTool(name="bun", path=f"{self.root}/opt/bun", found=False),
                RegisteredTool(name="node", path=f"{self.root}/opt/node", found=False),
                RegisteredTool(name="npm", path=f"{self.root}/opt/npm", found=True),
            ),
        )

    def test_should_list_nothing_on_a_machine_no_tool_was_ever_registered_on(self):
        # Act
        tools = list_linked_tools(self.paths)

        # Assert
        self.assertEqual(tools, ())
