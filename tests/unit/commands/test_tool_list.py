import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from brigade.commands.tool_list import COMMAND
from tests.unit.create_executable import create_executable
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.write_machine_configuration import write_machine_configuration


class ToolListTest(unittest.TestCase):
    def test_should_list_each_tool_with_what_it_overrides_and_whether_its_path_is_found(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        paths = create_test_paths(root, executable_search_path=f"{root}/state/tools:{root}/bin")
        create_executable(root / "opt" / "node")
        create_executable(root / "state" / "tools" / "node")
        create_executable(root / "bin" / "node")
        write_machine_configuration(paths, f'[tools]\nnode = "{root}/opt/node"\nnpm = "{root}/opt/npm"\n')

        # Act
        document = COMMAND.run(Namespace(), create_test_runtime(paths))

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "tools": [
                    {"name": "node", "path": f"{root}/opt/node", "found": True, "overrides": f"{root}/bin/node"},
                    {"name": "npm", "path": f"{root}/opt/npm", "found": False, "overrides": None},
                ],
            },
        )

    def test_should_print_one_row_per_tool(self):
        # Arrange
        document = {
            "schema_version": 1,
            "tools": [
                {"name": "node", "path": "/opt/node", "found": True, "overrides": "/usr/bin/node"},
                {"name": "npm", "path": "/opt/npm", "found": False, "overrides": None},
            ],
        }

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(
            text,
            "name  path       state      overrides\n"
            "node  /opt/node  found      /usr/bin/node\n"
            "npm   /opt/npm   not found  -",
        )

    def test_should_say_that_no_tool_is_registered(self):
        # Act
        text = COMMAND.render_text({"schema_version": 1, "tools": []})

        # Assert
        self.assertEqual(text, "no tool registered")
