import unittest
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.git.read_branch_commits import RemoteReading
from brigade.tick.read_heads_of_projects import HeadsReading, read_heads_of_projects
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.create_test_runtime import create_test_runtime


def create_project(name: str, forge: str) -> Entity:
    return Entity(
        name=name, fields=(EntityField(name="PATH", value=f"/srv/{name}"), EntityField(name="FORGE", value=forge))
    )


SHOP = create_project("shop", "github")
DEPOT = create_project("depot", "none")
OAK = create_project("oak", "github")


class ReadHeadsOfProjectsTest(unittest.TestCase):
    def test_should_read_the_remote_of_a_project_on_a_forge_and_the_clone_of_one_off_a_forge(self):
        # Arrange
        reader = BranchReaderDouble({"/srv/shop": {"main": "0123abc"}, "/srv/depot": {"main": "fedcba9"}})
        runtime = create_test_runtime(read_branch_commits=reader.read)

        # Act
        reading = read_heads_of_projects(runtime, (SHOP, DEPOT), lambda project, key: {f"{project.name}_{key}": "t0k"})

        # Assert
        self.assertEqual(
            reading, HeadsReading(heads={"shop": {"main": "0123abc"}, "depot": {"main": "fedcba9"}}, failures={})
        )
        self.assertEqual(
            reader.readings,
            [
                RemoteReading(repository=Path("/srv/shop"), remote="origin", environment={"shop_cli": "t0k"}),
                RemoteReading(repository=Path("/srv/depot"), remote=".", environment={"depot_cli": "t0k"}),
            ],
        )

    def test_should_read_the_other_projects_when_the_reading_of_one_fails(self):
        # Arrange
        reader = BranchReaderDouble({"/srv/shop": {"main": "0123abc"}})
        runtime = create_test_runtime(read_branch_commits=reader.read)

        # Act
        reading = read_heads_of_projects(runtime, (OAK, SHOP), lambda project, key: {})

        # Assert
        self.assertEqual(
            reading,
            HeadsReading(heads={"shop": {"main": "0123abc"}}, failures={"oak": "/srv/oak does not answer"}),
        )
