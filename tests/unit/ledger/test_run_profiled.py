import unittest

from brigade.ledger.declare_event_shape import declare_event_shape
from brigade.ledger.run_profiled import CheckProfile, FamilyProfile, FirstContext, RunProfiled

WHOLE_PROFILE = RunProfiled(
    run="r1",
    segment=2,
    reading="whole",
    families={"test": FamilyProfile(acts=1.5, result_size=200, tool_ms=5000, cost_usd=0.5)},
    checks=(
        CheckProfile(kind="test", outcome="red", commit="48537f8", duration_ms=900, failed_command="pytest"),
        CheckProfile(kind="lint", outcome="pass"),
    ),
    finished_at="2026-11-20T10:00:30Z",
    model_ms=5000,
    tool_ms=10000,
    idle_ms=0,
    first_context=FirstContext(tokens=100, cost_usd=2.0),
)
WHOLE_DOCUMENT = {
    "run": "r1",
    "segment": 2,
    "reading": "whole",
    "families": {"test": {"acts": 1.5, "result_size": 200, "tool_ms": 5000, "cost_usd": 0.5}},
    "checks": [
        {"kind": "test", "outcome": "red", "commit": "48537f8", "duration_ms": 900, "failed_command": "pytest"},
        {"kind": "lint", "outcome": "pass"},
    ],
    "finished_at": "2026-11-20T10:00:30Z",
    "model_ms": 5000,
    "tool_ms": 10000,
    "idle_ms": 0,
    "first_context": {"tokens": 100, "cost_usd": 2.0},
}
BARE_PROFILE = RunProfiled(
    run="r1",
    segment=2,
    reading="cut",
    families={"text": FamilyProfile(acts=1.0, result_size=0)},
    checks=(),
    first_context=FirstContext(tokens=100),
)
BARE_DOCUMENT = {
    "run": "r1",
    "segment": 2,
    "reading": "cut",
    "families": {"text": {"acts": 1.0, "result_size": 0}},
    "checks": [],
    "first_context": {"tokens": 100},
}
NOTHING_READ = RunProfiled(run="r1", segment=2, reading="nothing", families={}, checks=())
NOTHING_DOCUMENT = {"run": "r1", "segment": 2, "reading": "nothing", "families": {}, "checks": []}


class RunProfiledTest(unittest.TestCase):
    def test_should_write_its_measures_and_leave_an_unreported_one_out_of_its_line(self):
        for profile, document in [
            (WHOLE_PROFILE, WHOLE_DOCUMENT),
            (BARE_PROFILE, BARE_DOCUMENT),
            (NOTHING_READ, NOTHING_DOCUMENT),
        ]:
            with self.subTest(reading=profile.reading):
                # Act
                written = profile.to_document()

                # Assert
                self.assertEqual(written, document)

    def test_should_read_back_the_line_it_wrote(self):
        for profile, document in [
            (WHOLE_PROFILE, WHOLE_DOCUMENT),
            (BARE_PROFILE, BARE_DOCUMENT),
            (NOTHING_READ, NOTHING_DOCUMENT),
        ]:
            with self.subTest(reading=profile.reading):
                # Act
                read = RunProfiled.from_document(document)

                # Assert
                self.assertEqual(read, profile)

    def test_should_require_the_fields_every_line_carries_and_none_of_its_measures(self):
        # Act
        shape = declare_event_shape(RunProfiled)

        # Assert
        self.assertEqual(shape.keys(), {"run", "segment", "reading", "families", "checks"})
