import tempfile
import unittest
from pathlib import Path

from brigade.commands._equip_project_forge import equip_project_forge
from brigade.corpus.read_entities import Entity, EntityField
from brigade.forge_checks.project_forge import ProjectForge
from brigade.system.parse_configuration import Configuration
from tests.unit.commands.create_plugin_resolver import create_plugin_resolver
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_double import ForgeDouble

OAK = Entity(name="oak", fields=(EntityField(name="FORGE", value="github"),))
ELM = Entity(name="elm", fields=(EntityField(name="FORGE", value="github"),))


class EquipProjectForgeTest(unittest.TestCase):
    def test_should_equip_each_project_with_its_forge_and_the_environment_of_the_cli_login_read_once(self):
        # Arrange
        forge = ForgeDouble(
            {"read_login_environment": lambda request: {"schema_version": 1, "environment": {"GH_TOKEN": "of-octo"}}}
        )
        runtime = create_test_runtime(
            create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory()))),
            resolve_plugin=create_plugin_resolver({("forge", "github"): forge}),
        )
        equip = equip_project_forge(runtime, Configuration(forge_accounts={"cli": "octo"}))
        equip(OAK)

        # Act
        access = equip(ELM)

        # Assert
        self.assertEqual(
            access, ProjectForge(project=ELM, forge=forge, forge_name="github", environment={"GH_TOKEN": "of-octo"})
        )
        self.assertEqual(forge.list_operations(), ["read_login_environment"])
