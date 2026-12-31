import tempfile
import unittest
from pathlib import Path

from brigade.system.read_registered_tools import read_registered_tools


class ReadRegisteredToolsTest(unittest.TestCase):
    def setUp(self):
        self.configuration = Path(self.enterContext(tempfile.TemporaryDirectory())) / "config.toml"

    def test_should_read_the_tools_of_the_configuration_file(self):
        # Arrange
        self.configuration.write_text('[tools]\nnode = "/opt/node/bin/node"\n', encoding="utf-8")

        # Act
        tools = read_registered_tools(self.configuration)

        # Assert
        self.assertEqual(tools, {"node": "/opt/node/bin/node"})

    def test_should_read_no_tool_on_a_machine_without_a_configuration_file(self):
        # Act
        tools = read_registered_tools(self.configuration)

        # Assert
        self.assertEqual(tools, {})
