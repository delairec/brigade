import argparse
import io
import tempfile
import unittest
from pathlib import Path

from brigade.commands.adapter_recorded_acts import COMMAND, adapter_recorded_acts
from brigade.system.ask_configured_client import ConfiguredClientAnswer
from tests.unit.commands.create_plugin_resolver import ScriptedClient, create_plugin_resolver
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime

RECORDED_ACTS_REQUEST = '{"schema_version": 1, "output": "Reading."}'
RECORDED_ACTS_ANSWER = {
    "schema_version": 1,
    "cut": True,
    "started_at": None,
    "token_weights": None,
    "turns": [],
    "acts": [],
}


class AdapterRecordedActsTextTest(unittest.TestCase):
    def test_should_print_the_answer_of_the_adapter_as_indented_json(self):
        # Arrange
        document = {"schema_version": 1, "acts": []}

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(text, '{\n  "schema_version": 1,\n  "acts": []\n}')


class AdapterRecordedActsRequestTest(unittest.TestCase):
    def test_should_read_the_request_on_stdin(self):
        # Arrange
        options = argparse.Namespace(standard_input=io.StringIO(RECORDED_ACTS_REQUEST))

        # Act
        request = COMMAND.read_request(options)

        # Assert
        self.assertEqual(request, RECORDED_ACTS_REQUEST)


class AdapterRecordedActsExitCodeTest(unittest.TestCase):
    def test_should_exit_0_once_the_adapter_answered(self):
        # Act
        exit_code = COMMAND.decide_exit_code(RECORDED_ACTS_ANSWER)

        # Assert
        self.assertEqual(exit_code, 0)


class AdapterRecordedActsOfTheConfiguredClientTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        client = ScriptedClient({"recorded-acts": RECORDED_ACTS_ANSWER})
        self.runtime = create_test_runtime(
            create_test_paths(Path(self.root.name)),
            resolve_plugin=create_plugin_resolver({("client", "scripted"): client}),
        )
        self.runtime.paths.config_root.mkdir(parents=True)
        self.runtime.paths.configuration_file.write_text('client = "scripted"\n')

    def test_should_answer_the_actions_the_configured_client_reads_in_the_output(self):
        # Act
        answer = adapter_recorded_acts(RECORDED_ACTS_REQUEST, self.runtime)

        # Assert
        self.assertEqual(
            answer, ConfiguredClientAnswer(client="scripted", slot_clients={}, document=RECORDED_ACTS_ANSWER)
        )
