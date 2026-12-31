import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.registry.list_project_settings import list_project_settings


class ListProjectSettingsTest(unittest.TestCase):
    def test_should_list_one_entry_per_value_of_every_field_neither_discovered_nor_the_status(self):
        # Arrange
        project = Entity(
            name="app",
            fields=(
                EntityField(name="PATH", value="/srv/app"),
                EntityField(name="REMOTE", value="acme/app"),
                EntityField(name="MAIN", value="main"),
                EntityField(name="CORPUS", value="corpus"),
                EntityField(name="MODE", value="area"),
                EntityField(name="FORGE", value="github"),
                EntityField(name="DESC", value="the shop"),
                EntityField(name="PUBLIC", value="alice"),
                EntityField(name="PUBLIC", value="bob"),
                EntityField(name="STATUS", value="paused"),
                EntityField(name="RATIONALE", value="paused for the holidays"),
            ),
        )

        # Act
        settings = list_project_settings(project)

        # Assert
        self.assertEqual(
            settings,
            (
                EntityField(name="DESC", value="the shop"),
                EntityField(name="PUBLIC", value="alice"),
                EntityField(name="PUBLIC", value="bob"),
                EntityField(name="RATIONALE", value="paused for the holidays"),
            ),
        )
