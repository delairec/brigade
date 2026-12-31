import tempfile
import unittest
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.system.check_places import CheckPlaces
from brigade.system.collector_places import CollectorPlaces
from brigade.system.link_registered_tools import link_registered_tools
from brigade.system.resolve_plugin import ClientExecutableCaller, PluginSources, resolve_plugin
from tests.unit.create_test_paths import create_test_paths
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner
from tests.unit.refuse_to_run import refuse_to_run

NO_SOURCES_NEEDED = None
NO_EXECUTABLE_DIRECTORY = ""


class ResolvePluginRefusalTest(unittest.TestCase):
    def test_should_refuse_a_client_name_no_adapter_can_carry(self):
        # Arrange
        sources = PluginSources(executable_search_path=NO_EXECUTABLE_DIRECTORY, run_process=refuse_to_run)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("client", "claude.code", sources)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "no client adapter claude.code: no built-in module and no brigade-client-claude.code on PATH",
        )

    def test_should_refuse_a_built_in_plugin_brigade_does_not_ship(self):
        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("forge", "gitlab", NO_SOURCES_NEEDED)

        # Assert
        self.assertEqual(str(refusal.exception), "no forge plugin gitlab")

    def test_should_refuse_a_scheduler_brigade_does_not_ship(self):
        # Arrange
        rows = [
            ("launchd", "no scheduler plugin launchd"),
            ("data", "no scheduler plugin data"),
            ("__init__", "no scheduler plugin __init__"),
        ]
        for name, expected_refusal in rows:
            with self.subTest(name=name):
                # Act
                with self.assertRaises(BrigadeError) as refusal:
                    resolve_plugin("scheduler", name, NO_SOURCES_NEEDED)

                # Assert
                self.assertEqual(str(refusal.exception), expected_refusal)

    def test_should_refuse_a_document_plugin_brigade_does_not_ship(self):
        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("progress_form", "yaml", NO_SOURCES_NEEDED)

        # Assert
        self.assertEqual(str(refusal.exception), "no progress_form plugin yaml")

    def test_should_refuse_a_kind_of_plugin_brigade_does_not_know(self):
        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("output", "github", NO_SOURCES_NEEDED)

        # Assert
        self.assertEqual(str(refusal.exception), "no plugin kind output")

    def test_should_refuse_a_client_found_neither_among_the_modules_nor_on_path(self):
        # Arrange
        sources = PluginSources(executable_search_path=NO_EXECUTABLE_DIRECTORY, run_process=refuse_to_run)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("client", "frobnicate", sources)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "no client adapter frobnicate: no built-in module and no brigade-client-frobnicate on PATH",
        )

    def test_should_not_take_a_helper_module_of_the_adapters_for_a_client_adapter(self):
        # Arrange
        sources = PluginSources(executable_search_path=NO_EXECUTABLE_DIRECTORY, run_process=refuse_to_run)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            resolve_plugin("client", "describe-unreadable-output", sources)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "no client adapter describe-unreadable-output: no built-in module and no"
            " brigade-client-describe-unreadable-output on PATH",
        )


class ResolvePluginOfAnExecutableClientTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.executable = Path(self.root.name) / "brigade-client-scripted"
        self.executable.write_text("#!/bin/sh\n")
        self.executable.chmod(0o755)

    def test_should_answer_through_the_executable_of_the_client_on_path(self):
        # Arrange
        sources = PluginSources(executable_search_path=self.root.name, run_process=refuse_to_run)

        # Act
        client = resolve_plugin("client", "scripted", sources)

        # Assert
        self.assertEqual(
            client,
            ClientExecutableCaller(name="scripted", executable=str(self.executable), run_process=refuse_to_run),
        )


class ResolvePluginOfACollectorTest(unittest.TestCase):
    def test_should_resolve_the_collector_among_its_places(self):
        # Arrange
        places = CollectorPlaces(
            project_directory=Path("/nonexistent/shop/.brigade/collectors"),
            machine_directory=Path("/nonexistent/config/collectors"),
            executable_search_path=NO_EXECUTABLE_DIRECTORY,
        )

        # Act
        collector = resolve_plugin("collector", "pr-list", NO_SOURCES_NEEDED, places)

        # Assert
        self.assertEqual(collector.source, "built-in")


def place_executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)


class ResolvePluginOfACheckTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        root = Path(self.root.name)
        self.holding = root / "holding"
        self.empty = root / "empty"
        self.search_path = str(root / "bin")
        place_executable(self.holding / "ancestry")
        place_executable(root / "bin" / "brigade-check-ancestry")
        self.empty.mkdir()

    def test_should_resolve_a_check_from_the_first_of_its_four_places_holding_it(self):
        # Arrange
        rows = [
            (CheckPlaces(self.holding, self.holding, self.search_path), "project"),
            (CheckPlaces(self.empty, self.holding, self.search_path), "machine"),
            (CheckPlaces(self.empty, self.empty, self.search_path), "PATH"),
            (CheckPlaces(self.empty, self.empty, NO_EXECUTABLE_DIRECTORY), "built-in"),
        ]
        for places, expected_source in rows:
            with self.subTest(expected_source=expected_source):
                # Act
                check = resolve_plugin("check", "ancestry", NO_SOURCES_NEEDED, places)

                # Assert
                self.assertEqual(check.source, expected_source)

    def test_should_find_a_registered_tool_after_a_plugin_of_the_project_or_of_the_machine(self):
        # Arrange
        paths = create_test_paths(Path(self.root.name), executable_search_path=f"{self.root.name}/state/tools")
        link_registered_tools(paths, {"brigade-check-ancestry": f"{self.search_path}/brigade-check-ancestry"})
        rows = [
            (CheckPlaces(self.holding, self.empty, paths.executable_search_path), "project"),
            (CheckPlaces(self.empty, self.holding, paths.executable_search_path), "machine"),
            (CheckPlaces(self.empty, self.empty, paths.executable_search_path), "PATH"),
        ]
        for places, expected_source in rows:
            with self.subTest(expected_source=expected_source):
                # Act
                check = resolve_plugin("check", "ancestry", NO_SOURCES_NEEDED, places)

                # Assert
                self.assertEqual(check.source, expected_source)


class ClientExecutableCallerTest(unittest.TestCase):
    def test_should_refuse_an_answer_that_is_no_json_document(self):
        # Arrange
        caller = ClientExecutableCaller(
            name="local",
            executable="/usr/local/bin/brigade-client-local",
            run_process=RecordingProcessRunner(
                {("/usr/local/bin/brigade-client-local", "probe"): ProcessAnswer(stdout="Usage: local\n")}
            ),
        )

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            caller.answer("probe", {"schema_version": 1})

        # Assert
        self.assertEqual(str(refusal.exception), "client adapter local answered probe with no JSON document")
