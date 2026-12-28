import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.tick.list_active_projects import list_active_projects
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.tick.create_registry_runtime import create_registry_paths, create_registry_runtime

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
NO_HEADS = {}


class ListActiveProjectsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_should_leave_out_a_paused_project(self):
        # Arrange
        registry = {"PROJECT": {"oak": (("PATH", "/srv/oak"), ("STATUS", "paused")), "shop": (("PATH", "/srv/shop"),)}}
        runtime = create_registry_runtime(create_registry_paths(self.root), registry, BranchReaderDouble(NO_HEADS), NOW)

        # Act
        projects = list_active_projects(runtime)

        # Assert
        self.assertEqual(projects, (Entity(name="shop", fields=(EntityField(name="PATH", value="/srv/shop"),)),))

    def test_should_list_no_project_on_a_machine_without_a_registry(self):
        # Arrange
        runtime = create_test_runtime(create_test_paths(self.root))

        # Act
        projects = list_active_projects(runtime)

        # Assert
        self.assertEqual(projects, ())
