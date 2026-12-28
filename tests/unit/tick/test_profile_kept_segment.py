import json
import tempfile
import unittest
from pathlib import Path

from brigade.adapters.clients import claude_code
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.read_ledger import read_ledger
from brigade.ledger.run_profiled import FamilyProfile, FirstContext, RunProfiled
from brigade.system.parse_configuration import Configuration
from brigade.tick.actions import ProfileKeptSegment
from brigade.tick.plan_kept_profiles import plan_kept_profiles
from brigade.tick.profile_kept_segment import BoundClients, profile_kept_segment
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime

MESSAGE = {
    "type": "assistant",
    "timestamp": "2026-11-20T10:00:00.000Z",
    "message": {
        "id": "m1",
        "content": [{"type": "tool_use", "id": "c1", "name": "Read", "input": {"file_path": "/srv/oak/tasks.awawa"}}],
        "usage": {
            "input_tokens": 0,
            "output_tokens": 1,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    },
}
PROFILE = RunProfiled(
    run="r1",
    segment=1,
    reading="cut",
    families={"project_corpus": FamilyProfile(acts=1.0, result_size=0, tool_ms=0, cost_usd=0.5)},
    checks=(),
    finished_at="2026-11-20T10:01:00Z",
    model_ms=0,
    tool_ms=0,
    idle_ms=0,
    first_context=FirstContext(tokens=0, cost_usd=0.0),
)


CLIENTS = BoundClients(Configuration(), resolve_client={"claude-code": claude_code}.__getitem__)


class ProfileKeptSegmentTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        paths = create_test_paths(Path(root.name))
        self.runtime = create_test_runtime(paths)
        self.run_directory = paths.state_root / "runs" / "r1"
        self.segment_directory = self.run_directory / "segments" / "1"
        self.segment_directory.mkdir(parents=True)
        (self.segment_directory / "stdout.log").write_text(json.dumps(MESSAGE) + "\n")
        (self.segment_directory / "result.json").write_text(
            '{"ts": "2026-11-20T10:01:00Z", "client": "claude-code", "cost_usd": 0.5}'
        )
        (self.run_directory / "run.json").write_text('{"worktree": "/srv/oak"}')

    def read_events(self) -> tuple[LedgerEntry, ...]:
        return read_ledger(self.runtime.paths.state_root).entries

    def apply_the_plan_of_a_tick(self) -> None:
        for action in plan_kept_profiles(self.run_directory.parent, self.read_events()):
            profile_kept_segment(self.runtime, CLIENTS, action)

    def test_should_append_the_profile_of_a_kept_segment_once_however_many_ticks_read_the_kept_runs(self):
        # Arrange
        self.apply_the_plan_of_a_tick()

        # Act
        self.apply_the_plan_of_a_tick()

        # Assert
        self.assertEqual(self.read_events(), (LedgerEntry(instant=FIXED_NOW, event=PROFILE),))

    def test_should_say_that_nothing_was_read_of_a_segment_whose_documents_are_damaged(self):
        for result, run in [
            ("not JSON", '{"worktree": "/srv/oak"}'),
            ("{}", '{"worktree": "/srv/oak"}'),
            ('{"client": "claude-code"}', '{"worktree": "/srv/oak"}'),
            ('{"ts": "yesterday", "client": "claude-code"}', '{"worktree": "/srv/oak"}'),
            ('{"ts": "2026-11-20T10:01:00Z", "client": "claude-code", "cost_usd": "much"}', '{"worktree": "/srv/oak"}'),
            ('{"ts": "2026-11-20T10:01:00Z", "client": "claude-code"}', "{}"),
        ]:
            with self.subTest(result=result, run=run):
                # Arrange
                (self.segment_directory / "result.json").write_text(result)
                (self.run_directory / "run.json").write_text(run)

                # Act
                profile_kept_segment(self.runtime, CLIENTS, ProfileKeptSegment(run="r1", segment=1))

                # Assert
                self.assertEqual(
                    self.read_events()[-1].event,
                    RunProfiled(run="r1", segment=1, reading="nothing", families={}, checks=()),
                )

    def test_should_say_that_nothing_was_read_of_a_segment_whose_run_record_is_gone(self):
        # Arrange
        (self.run_directory / "run.json").unlink()

        # Act
        profile_kept_segment(self.runtime, CLIENTS, ProfileKeptSegment(run="r1", segment=1))

        # Assert
        self.assertEqual(self.read_events()[0].event.reading, "nothing")

    def test_should_read_a_cost_written_without_decimals(self):
        # Arrange
        (self.segment_directory / "result.json").write_text(
            '{"ts": "2026-11-20T10:01:00Z", "client": "claude-code", "cost_usd": 1}'
        )

        # Act
        profile_kept_segment(self.runtime, CLIENTS, ProfileKeptSegment(run="r1", segment=1))

        # Assert
        self.assertEqual(self.read_events()[0].event.families["project_corpus"].cost_usd, 1.0)

    def test_should_hold_no_cost_of_a_segment_whose_result_names_none(self):
        # Arrange
        (self.segment_directory / "result.json").write_text('{"ts": "2026-11-20T10:01:00Z", "client": "claude-code"}')

        # Act
        profile_kept_segment(self.runtime, CLIENTS, ProfileKeptSegment(run="r1", segment=1))

        # Assert
        self.assertEqual(
            self.read_events()[0].event.families,
            {"project_corpus": FamilyProfile(acts=1.0, result_size=0, tool_ms=0)},
        )
