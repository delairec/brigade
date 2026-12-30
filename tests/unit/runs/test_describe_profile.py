import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.errors import BrigadeError
from brigade.ledger.run_profiled import FamilyProfile, RunProfiled
from brigade.runs.describe_profile import ProfiledSegment, describe_profile
from brigade.system.parse_configuration import Configuration
from tests.unit.create_test_runtime import create_test_runtime

NOTHING_READ = RunProfiled(
    run="r1", segment=2, reading="nothing", families={}, checks=(), finished_at="2026-11-20T10:01:00Z"
)


class ClientReadingActsDouble:
    def __init__(self, instant: str):
        self._instant = instant

    def answer(self, operation: str, request: dict) -> dict:
        if (operation, request["output"]) != ("recorded-acts", "the stream"):
            raise BrigadeError(f"asked {operation} of {request['output']}")
        progress_file = f"{request['settings']['run_directory']}/progress.awawa"
        act = {
            "turn": 0,
            "shape": "edit",
            "command": None,
            "target": progress_file,
            "issued_at": self._instant,
            "answered_at": None,
            "result": "absent",
            "result_size": 0,
            "output": "",
            "output_path": None,
            "failed": False,
        }
        return {
            "schema_version": 1,
            "cut": False,
            "started_at": None,
            "token_weights": None,
            "turns": [{"message_instants": [self._instant], "finished": True, "usage": None}],
            "acts": [act],
        }


class ClientRefusingDouble:
    def answer(self, operation: str, request: dict) -> dict:
        raise BrigadeError(f"the scripted client adapter does not answer {operation}")


class DescribeProfileTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.run_directory = Path(root.name) / "r1"
        self.segment_directory = self.run_directory / "segments" / "2"
        self.segment_directory.mkdir(parents=True)

    def describe(self, client) -> RunProfiled:
        segment = ProfiledSegment(
            run_directory=self.run_directory,
            segment=2,
            finished_at=datetime(2026, 11, 20, 10, 1, tzinfo=UTC),
            client="scripted",
            worktree="/srv/oak",
            cost_usd=None,
        )
        configuration = Configuration(clients={"scripted": {"run_directory": str(self.run_directory)}})
        return describe_profile(segment, client, configuration, create_test_runtime())

    def test_should_profile_the_acts_the_adapter_reads_in_the_output_of_the_segment(self):
        # Arrange
        (self.segment_directory / "stdout.log").write_text("the stream", encoding="utf-8")

        # Act
        profile = self.describe(ClientReadingActsDouble("2026-11-20T10:00:00Z"))

        # Assert
        self.assertEqual(
            profile,
            RunProfiled(
                run="r1",
                segment=2,
                reading="whole",
                families={"progress": FamilyProfile(acts=1.0, result_size=0, tool_ms=0)},
                checks=(),
                finished_at="2026-11-20T10:01:00Z",
                model_ms=0,
                tool_ms=0,
                idle_ms=0,
            ),
        )

    def test_should_say_that_nothing_was_read_of_a_segment_its_adapter_cannot_read(self):
        # Arrange
        (self.segment_directory / "stdout.log").write_text("the stream", encoding="utf-8")
        for client in (ClientRefusingDouble(), ClientReadingActsDouble("yesterday")):
            with self.subTest(client=client):
                # Act
                profile = self.describe(client)

                # Assert
                self.assertEqual(profile, NOTHING_READ)

    def test_should_say_that_nothing_was_read_of_a_client_never_launched(self):
        # Act
        profile = self.describe(ClientReadingActsDouble("2026-11-20T10:00:00Z"))

        # Assert
        self.assertEqual(profile, NOTHING_READ)
