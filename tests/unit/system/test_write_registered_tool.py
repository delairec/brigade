import tempfile
import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.write_registered_tool import write_registered_tool
from tests.unit.create_test_paths import create_test_paths
from tests.unit.read_links import read_links
from tests.unit.write_machine_configuration import write_machine_configuration


class WriteRegisteredToolTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root)

    def test_should_write_the_line_of_the_tool_and_link_it(self):
        # Arrange
        configuration = write_machine_configuration(self.paths, "# mine\r\n[tools]\r\n")

        # Act
        write_registered_tool(self.paths, "node", "/opt/node")

        # Assert
        self.assertEqual(configuration.read_bytes(), b'# mine\r\n[tools]\r\nnode = "/opt/node"\r\n')
        self.assertEqual(read_links(self.root / "state" / "tools"), {"node": "/opt/node"})

    def test_should_remove_the_line_of_the_tool_and_its_link(self):
        # Arrange
        configuration = write_machine_configuration(self.paths, '[tools]\nnode = "/opt/node"\nnpm = "/opt/npm"\n')

        # Act
        write_registered_tool(self.paths, "node", None)

        # Assert
        self.assertEqual(configuration.read_text(encoding="utf-8"), '[tools]\nnpm = "/opt/npm"\n')
        self.assertEqual(read_links(self.root / "state" / "tools"), {"npm": "/opt/npm"})

    def test_should_write_through_a_configuration_file_that_is_a_link(self):
        # Arrange
        kept_elsewhere = self.root / "dotfiles.toml"
        kept_elsewhere.write_text("[tools]\n", encoding="utf-8")
        self.paths.config_root.mkdir()
        self.paths.configuration_file.symlink_to(kept_elsewhere)

        # Act
        write_registered_tool(self.paths, "node", "/opt/node")

        # Assert
        self.assertEqual(kept_elsewhere.read_text(encoding="utf-8"), '[tools]\nnode = "/opt/node"\n')
        self.assertEqual(self.paths.configuration_file.readlink(), kept_elsewhere)

    def test_should_refuse_on_a_machine_without_a_configuration_file(self):
        # Act
        with self.assertRaises(BrigadeError) as raised:
            write_registered_tool(self.paths, "node", "/opt/node")

        # Assert
        self.assertEqual(str(raised.exception), f"no configuration at {self.root}/config/config.toml; run brigade init")
