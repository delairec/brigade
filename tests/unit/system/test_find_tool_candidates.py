import tempfile
import unittest
from pathlib import Path

from brigade.system.find_tool_candidates import find_tool_candidates
from tests.unit.create_executable import create_executable

LONGER_THAN_A_FILE_NAME = "v" * 300


class FindToolCandidatesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.versions = self.root / "versions"
        self.versions.mkdir()

    def test_should_list_each_sibling_of_the_directory_gone_that_holds_the_rest_of_the_path(self):
        # Arrange
        create_executable(self.versions / "v24.1.0" / "bin" / "node")
        create_executable(self.versions / "v20.9.0" / "bin" / "node")
        create_executable(self.versions / "v18.0.0" / "bin" / "npm")
        (self.versions / "v16.0.0" / "bin").mkdir(parents=True)
        (self.versions / "v16.0.0" / "bin" / "node").write_text("not executable", encoding="utf-8")
        create_executable(self.versions / "node")

        # Act
        candidates = find_tool_candidates(f"{self.versions}/v22.0.0/bin/node")

        # Assert
        self.assertEqual(candidates, (f"{self.versions}/v20.9.0/bin/node", f"{self.versions}/v24.1.0/bin/node"))

    def test_should_list_the_siblings_by_name_whatever_the_order_they_were_installed_in(self):
        # Arrange
        create_executable(self.versions / "v23" / "node")
        create_executable(self.versions / "v20" / "node")
        create_executable(self.versions / "v24" / "node")
        create_executable(self.versions / "v19" / "node")
        create_executable(self.versions / "v21" / "node")

        # Act
        candidates = find_tool_candidates(f"{self.versions}/v22/node")

        # Assert
        self.assertEqual(
            candidates,
            (
                f"{self.versions}/v19/node",
                f"{self.versions}/v20/node",
                f"{self.versions}/v21/node",
                f"{self.versions}/v23/node",
                f"{self.versions}/v24/node",
            ),
        )

    def test_should_list_nothing_where_no_directory_of_the_path_is_gone(self):
        # Arrange
        create_executable(self.versions / "v24.1.0" / "node")
        (self.versions / "v22.0.0").mkdir()

        # Act
        candidates = find_tool_candidates(f"{self.versions}/v22.0.0/node")

        # Assert
        self.assertEqual(candidates, ())

    def test_should_list_nothing_beside_a_path_the_system_cannot_read(self):
        # Act
        candidates = find_tool_candidates(f"{self.versions}/{LONGER_THAN_A_FILE_NAME}/bin/node")

        # Assert
        self.assertEqual(candidates, ())

    def test_should_list_nothing_beside_a_path_whose_siblings_cannot_be_listed(self):
        # Arrange
        self.versions.chmod(0o300)
        self.addCleanup(self.versions.chmod, 0o700)

        # Act
        candidates = find_tool_candidates(f"{self.versions}/v22.0.0/bin/node")

        # Assert
        self.assertEqual(candidates, ())
