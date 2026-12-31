import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.read_tools_table import read_tools_table

CONFIGURATION = Path("/srv/config/brigade/config.toml")


class ReadToolsTableTest(unittest.TestCase):
    def test_should_read_the_path_registered_under_each_name(self):
        # Arrange
        document = {"client": "claude-code", "tools": {"node": "/opt/node/bin/node", "npm": "/opt/node/bin/npm"}}

        # Act
        tools = read_tools_table(document, CONFIGURATION)

        # Assert
        self.assertEqual(tools, {"node": "/opt/node/bin/node", "npm": "/opt/node/bin/npm"})

    def test_should_read_no_tool_in_a_configuration_that_registers_none(self):
        # Act
        tools = read_tools_table({"client": "claude-code"}, CONFIGURATION)

        # Assert
        self.assertEqual(tools, {})

    def test_should_refuse_what_registers_no_tool_naming_the_key_and_the_file(self):
        # Arrange
        rows = [
            ("node", "tools is a string, not a table, in /srv/config/brigade/config.toml"),
            ({"node": 22}, "tools.node is an integer, not a string, in /srv/config/brigade/config.toml"),
            (
                {"node": "bin/node"},
                "tools.node is bin/node, not an absolute path, in /srv/config/brigade/config.toml",
            ),
            (
                {"bin/node": "/opt/node"},
                (
                    "tools.bin/node names no program: a name holds no / and opens on no -, in"
                    " /srv/config/brigade/config.toml"
                ),
            ),
        ]
        for table, expected_error in rows:
            with self.subTest(table=table):
                # Act
                with self.assertRaises(BrigadeError) as raised:
                    read_tools_table({"tools": table}, CONFIGURATION)

                # Assert
                self.assertEqual(str(raised.exception), expected_error)
