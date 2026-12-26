import tempfile
import unittest
from pathlib import Path

from tests.cli.read_ledger_events import read_ledger_events
from tests.cli.temporary_machine import CLONE_ENTRY_POINT, TemporaryMachine
from tests.cli.temporary_project import TemporaryProject

DEPLOY = (
    'schema_version = 1\nname = "deploy"\ndescription = "a step no order runs"\nparams = []\nmax_wall = 5\n'
    '[[steps]]\nkind = "op"\nop = "merge"\n'
)
FINDING = "schema: steps[0].kind is 'op', not one of collect, command, gate, judge, output"


class BrigadeOrderOfARefusedRecipeTest(unittest.TestCase):
    def test_should_refuse_the_recipe_at_its_lint_then_at_its_order_and_start_no_run(self):
        # Arrange
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        machine = TemporaryMachine(root)
        machine.install_awawa(self)
        machine.run_init()
        project = TemporaryProject(root / "projects" / "shop", machine.describe_environment())
        project.write(".brigade/recipes/deploy.toml", DEPLOY)

        # Act
        linted = machine.run_brigade(CLONE_ENTRY_POINT, "recipe", "lint", "deploy", cwd=project.path)
        ordered = machine.run_brigade(CLONE_ENTRY_POINT, "order", "new", "deploy", cwd=project.path)

        # Assert
        self.assertEqual(linted.returncode, 1)
        self.assertEqual(linted.stdout, f"fail  recipe deploy (project)\n  {FINDING}\n")
        self.assertEqual(ordered.returncode, 1)
        self.assertIn(f"brigade recipe lint refuses the recipe deploy: {FINDING}", ordered.stderr)
        self.assertEqual(read_ledger_events(machine.state_home / "brigade" / "ledger"), [])
