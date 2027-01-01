import tempfile
import unittest
from pathlib import Path

from brigade.corpus.read_entities import Entity, EntityField
from brigade.system.parse_configuration import Configuration
from brigade.waves.recorded_plan import RecordedPlan
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.scripted_processes import ScriptedProcesses

MAIN_SHA = "def456"
BRANCH_FOUND = 0
BRANCH_NOT_FOUND = 1
ENTITY_NOT_SHOWN = 1


class PlanMergeTestCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.processes = ScriptedProcesses()
        self.runtime = create_test_runtime(create_test_paths(self.root), run_process=self.processes)
        self.configuration = Configuration()
        self.main_tree = self.runtime.paths.cache_root / "refs" / "shop" / MAIN_SHA
        self.main_tree.mkdir(parents=True)
        self.processes.answer(
            ("git", "rev-parse", "--verify", "--quiet", "--end-of-options", "main^{commit}"), stdout=f"{MAIN_SHA}\n"
        )

    def create_plan(self, forge: str = "none") -> RecordedPlan:
        project = Entity(
            name="shop",
            fields=(
                EntityField(name="PATH", value="/srv/shop"),
                EntityField(name="MAIN", value="main"),
                EntityField(name="FORGE", value=forge),
            ),
        )
        return RecordedPlan(project=project, request="shop_r1", milestone="M1")

    def script_plan_branch(self, exit_code: int) -> None:
        self.processes.answer(
            ("git", "rev-parse", "--verify", "--quiet", "refs/heads/plan/shop_r1"), exit_code=exit_code
        )

    def script_main_holding_the_milestone(self) -> None:
        self.processes.answer_entity(self.main_tree, "MILESTONE", "M1", (("TITLE", "Empty cart"),))

    def script_main_lacking_the_milestone(self) -> None:
        self.processes.answer(
            ("awawa", "show", "@MILESTONE.M1", "--json", str(self.main_tree)),
            exit_code=ENTITY_NOT_SHOWN,
            stderr="@MILESTONE.M1 is not defined in the workspace",
        )
