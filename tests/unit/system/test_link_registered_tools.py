import contextlib
import fcntl
import tempfile
import unittest
from pathlib import Path
from typing import TextIO

from brigade.errors import CannotWrite
from brigade.system.link_registered_tools import link_registered_tools
from tests.unit.create_test_paths import create_test_paths
from tests.unit.read_links import read_links


class StderrReleasingTheHolderDouble:
    def __init__(self, holder: TextIO, directory: Path):
        self.holder = holder
        self.directory = directory
        self.links_while_waiting = []

    def write(self, text: str) -> int:
        self.links_while_waiting.append(read_links(self.directory))
        fcntl.flock(self.holder, fcntl.LOCK_UN)
        return len(text)


class LinkRegisteredToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = create_test_paths(self.root)

    def test_should_link_each_tool_under_its_name(self):
        # Act
        link_registered_tools(self.paths, {"node": "/opt/node/bin/node", "npm": "/opt/node/bin/npm"})

        # Assert
        self.assertEqual(
            read_links(self.root / "state" / "tools"), {"node": "/opt/node/bin/node", "npm": "/opt/node/bin/npm"}
        )

    def test_should_follow_a_tool_registered_at_another_path_and_drop_one_registered_no_more(self):
        # Arrange
        link_registered_tools(self.paths, {"node": "/opt/node-22/bin/node", "npm": "/opt/node-22/bin/npm"})

        # Act
        link_registered_tools(self.paths, {"node": "/opt/node-24/bin/node"})

        # Assert
        self.assertEqual(read_links(self.root / "state" / "tools"), {"node": "/opt/node-24/bin/node"})

    def test_should_write_nothing_on_a_machine_that_registers_no_tool(self):
        # Act
        link_registered_tools(self.paths, {})

        # Assert
        self.assertEqual(list(self.root.iterdir()), [])

    def test_should_refuse_naming_the_directory_it_cannot_write(self):
        # Arrange
        (self.root / "state").mkdir()
        (self.root / "state" / "tools").write_text("no directory", encoding="utf-8")

        # Act
        with self.assertRaises(CannotWrite) as raised:
            link_registered_tools(self.paths, {"node": "/opt/node/bin/node"})

        # Assert
        self.assertIn(f"cannot write {self.root}/state/tools", str(raised.exception))

    def test_should_link_a_tool_over_what_an_interrupted_link_left_behind(self):
        # Arrange
        self.paths.state_root.mkdir(parents=True)
        (self.paths.state_root / ".tool-node").symlink_to("/opt/node-22/bin/node")

        # Act
        link_registered_tools(self.paths, {"node": "/opt/node-24/bin/node"})

        # Assert
        self.assertEqual(read_links(self.root / "state" / "tools"), {"node": "/opt/node-24/bin/node"})

    def test_should_leave_a_link_that_already_stands_as_it_is(self):
        # Arrange
        link_registered_tools(self.paths, {"node": "/opt/node/bin/node"})
        standing = self.paths.tool_directory / "node"
        inode = standing.lstat().st_ino

        # Act
        link_registered_tools(self.paths, {"node": "/opt/node/bin/node"})

        # Assert
        self.assertEqual(standing.lstat().st_ino, inode)

    def test_should_change_no_link_while_another_command_changes_them(self):
        # Arrange
        link_registered_tools(self.paths, {"node": "/opt/node-22/bin/node"})
        holder = self.enterContext((self.paths.lock_directory / "tools.lock").open("a", encoding="utf-8"))
        fcntl.flock(holder, fcntl.LOCK_EX)
        stderr = StderrReleasingTheHolderDouble(holder, self.paths.tool_directory)
        self.enterContext(contextlib.redirect_stderr(stderr))

        # Act
        link_registered_tools(self.paths, {"node": "/opt/node-24/bin/node"})

        # Assert
        self.assertEqual(stderr.links_while_waiting, [{"node": "/opt/node-22/bin/node"}])
