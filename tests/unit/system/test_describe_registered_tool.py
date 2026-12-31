import tempfile
import unittest
from pathlib import Path

from brigade.system.describe_registered_tool import describe_registered_tool
from brigade.system.registered_tool import RegisteredTool
from tests.unit.create_executable import create_executable


class DescribeRegisteredToolTest(unittest.TestCase):
    def test_should_say_what_a_registered_tool_overrides_or_that_its_path_is_not_found(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        create_executable(root / "node")
        rows = [
            (
                RegisteredTool(name="node", path="/opt/node/bin/node", found=True),
                f"node is /opt/node/bin/node, which overrides {root}/node on the PATH",
            ),
            (
                RegisteredTool(name="npm", path="/opt/node/bin/npm", found=True),
                "npm is /opt/node/bin/npm, which overrides nothing on the PATH",
            ),
            (
                RegisteredTool(name="node", path="/opt/node/bin/node", found=False),
                "node is not found at /opt/node/bin/node: the PATH is used in its place",
            ),
        ]
        for tool, expected_line in rows:
            with self.subTest(expected_line=expected_line):
                # Act
                line = describe_registered_tool(tool, str(root))

                # Assert
                self.assertEqual(line, expected_line)
