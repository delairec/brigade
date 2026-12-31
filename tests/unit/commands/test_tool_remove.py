import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from brigade.commands.tool_remove import COMMAND
from brigade.errors import BrigadeError
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.write_machine_configuration import write_machine_configuration


class ToolRemoveTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root)
        self.runtime = create_test_runtime(self.paths)
        self.configuration = write_machine_configuration(self.paths, '[tools]\nnode = "/opt/node"\nnpm = "/opt/npm"\n')

    def test_should_remove_the_line_of_the_tool_alone(self):
        # Act
        document = COMMAND.run(Namespace(name="node"), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "name": "node", "path": "/opt/node"})
        self.assertEqual(self.configuration.read_text(encoding="utf-8"), '[tools]\nnpm = "/opt/npm"\n')

    def test_should_refuse_a_name_that_is_not_registered(self):
        # Act
        with self.assertRaises(BrigadeError) as raised:
            COMMAND.run(Namespace(name="bun"), self.runtime)

        # Assert
        self.assertEqual(str(raised.exception), "bun is not a registered tool")

    def test_should_say_that_the_path_serves_the_name_again(self):
        # Act
        text = COMMAND.render_text({"schema_version": 1, "name": "node", "path": "/opt/node"})

        # Assert
        self.assertEqual(text, "removed node, which was /opt/node: the PATH is used in its place")

    def test_should_wake_a_sleeping_tick(self):
        # Act
        wake = COMMAND.wake

        # Assert
        self.assertEqual(wake, "once_run")
