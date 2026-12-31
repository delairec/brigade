import unittest

from brigade.commands._keep_check_readings import keep_check_readings
from tests.unit.commands.create_plugin_resolver import create_plugin_resolver
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.forge_checks.create_observed_check_run import create_observed_check_run
from tests.unit.forge_checks.create_required_checks_forge import create_required_checks_forge

LISTED_UNIT = {
    "pull_request": 12,
    "branch": "feature/B7-tides",
    "base": "integration/carts",
    "head": "0123abc",
    "name": "unit",
    "conclusion": "success",
    "completed_at": "2026-10-19T08:00:00Z",
}
ON_MAIN = {"repository": "/srv/oak", "branch": "main"}


class KeepCheckReadingsTest(unittest.TestCase):
    def test_should_ask_once_the_required_checks_and_note_the_check_runs_of_a_forge(self):
        # Arrange
        forge = create_required_checks_forge(
            {"main": ["unit"]}, list_check_runs={"schema_version": 1, "check_runs": [LISTED_UNIT]}
        )
        observed: dict = {}
        resolve_plugin = keep_check_readings(create_plugin_resolver({("forge", "github"): forge}), observed)
        runtime = create_test_runtime()
        resolve_plugin("forge", "github").list_required_checks(ON_MAIN, runtime)

        # Act
        resolve_plugin("forge", "github").list_required_checks(ON_MAIN, runtime)
        resolve_plugin("forge", "github").list_check_runs(ON_MAIN, runtime)

        # Assert
        self.assertEqual(forge.list_operations(), ["list_required_checks", "list_check_runs"])
        self.assertEqual(list(observed), [create_observed_check_run("unit", "success")])

    def test_should_hand_on_a_plugin_of_another_kind_as_it_is(self):
        # Arrange
        collector = object()
        observed: dict = {}
        resolve_plugin = keep_check_readings(create_plugin_resolver({("collector", "check-runs"): collector}), observed)

        # Act
        resolved = resolve_plugin("collector", "check-runs")

        # Assert
        self.assertIs(resolved, collector)
