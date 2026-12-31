import tempfile
import unittest
from pathlib import Path

from brigade.system.find_overridden_entry import find_overridden_entry
from brigade.system.registered_tool import RegisteredTool
from tests.unit.create_executable import create_executable


class FindOverriddenEntryTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.directory = self.root / "bin"
        create_executable(self.directory / "node")

    def test_should_name_the_program_the_path_would_have_found(self):
        # Arrange
        tool = RegisteredTool(name="node", path="/opt/node/bin/node", found=True)

        # Act
        entry = find_overridden_entry(tool, str(self.directory))

        # Assert
        self.assertEqual(entry, f"{self.root}/bin/node")

    def test_should_name_nothing_where_the_registered_tool_overrides_nothing(self):
        # Arrange
        rows = [
            ("absent from the PATH", RegisteredTool(name="npm", path="/opt/node/bin/npm", found=True)),
            ("the program of the PATH itself", RegisteredTool(name="node", path=f"{self.root}/bin/node", found=True)),
            ("a path not found", RegisteredTool(name="node", path="/opt/node/bin/node", found=False)),
        ]
        for case, tool in rows:
            with self.subTest(case=case):
                # Act
                entry = find_overridden_entry(tool, str(self.directory))

                # Assert
                self.assertIsNone(entry)
