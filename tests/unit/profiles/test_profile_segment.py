import unittest

from brigade.ledger.run_profiled import CheckProfile, FamilyProfile, FirstContext, RunProfiled
from brigade.profiles.act_places import ActPlaces
from brigade.profiles.profile_segment import SegmentReading, profile_segment
from tests.unit.profiles.create_recorded_acts import (
    create_act,
    create_record,
    create_shell_act,
    create_turn,
    create_usage,
)

FINISHED_AT = "2026-11-20T10:01:00Z"
PLACES = ActPlaces(worktree="/srv/oak", run_directory="/state/runs/r1", temporary_directory="/scratch")


def create_reading(record, cost_usd: float | None) -> SegmentReading:
    return SegmentReading(run="r1", segment=2, finished_at=FINISHED_AT, record=record, cost_usd=cost_usd, places=PLACES)


class ProfileSegmentTest(unittest.TestCase):
    def test_should_measure_the_acts_of_the_segment_by_family(self):
        # Arrange
        record = create_record(
            turns=(
                create_turn("2026-11-20T10:00:00Z", usage=create_usage(output_tokens=20, cache_creation=100)),
                create_turn("2026-11-20T10:00:15Z", usage=create_usage(output_tokens=40), finished=True),
            ),
            acts=(
                create_shell_act(
                    "pytest && git status", answered_at="2026-11-20T10:00:10Z", result_size=400, output="clean"
                ),
                create_act("text", turn=1),
            ),
        )

        # Act
        profile = profile_segment(create_reading(record, cost_usd=5.0))

        # Assert
        self.assertEqual(
            profile,
            RunProfiled(
                run="r1",
                segment=2,
                reading="whole",
                families={
                    "test": FamilyProfile(acts=0.5, result_size=200, tool_ms=5000, cost_usd=0.5),
                    "repository_state": FamilyProfile(acts=0.5, result_size=200, tool_ms=5000, cost_usd=0.5),
                    "text": FamilyProfile(acts=1.0, result_size=0, tool_ms=0, cost_usd=2.0),
                },
                checks=(CheckProfile(kind="test", outcome="pass"),),
                finished_at="2026-11-20T10:01:00Z",
                model_ms=5000,
                tool_ms=10000,
                idle_ms=0,
                first_context=FirstContext(tokens=100, cost_usd=2.0),
            ),
        )

    def test_should_leave_out_each_measure_the_client_did_not_record(self):
        # Arrange
        record = create_record(
            turns=(create_turn(usage=create_usage(output_tokens=20, cache_creation=None)),),
            acts=(create_act("text"),),
            token_weights=None,
        )

        # Act
        profile = profile_segment(create_reading(record, cost_usd=None))

        # Assert
        self.assertEqual(
            profile,
            RunProfiled(
                run="r1",
                segment=2,
                reading="whole",
                families={"text": FamilyProfile(acts=1.0, result_size=0)},
                checks=(),
                finished_at="2026-11-20T10:01:00Z",
            ),
        )

    def test_should_hold_the_first_context_without_a_cost_when_the_client_reports_none(self):
        # Arrange
        record = create_record(turns=(create_turn(usage=create_usage(output_tokens=1, cache_creation=70)),), acts=())

        # Act
        profile = profile_segment(create_reading(record, cost_usd=None))

        # Assert
        self.assertEqual(profile.first_context, FirstContext(tokens=70))

    def test_should_hold_no_first_context_when_the_first_message_gives_no_token(self):
        # Act
        profile = profile_segment(create_reading(create_record(turns=(create_turn(),), acts=()), cost_usd=None))

        # Assert
        self.assertIsNone(profile.first_context)

    def test_should_say_that_the_stream_was_cut(self):
        # Arrange
        record = create_record(turns=(create_turn(),), acts=(create_act("text"),), cut=True)

        # Act
        profile = profile_segment(create_reading(record, cost_usd=None))

        # Assert
        self.assertEqual(
            profile,
            RunProfiled(
                run="r1",
                segment=2,
                reading="cut",
                families={"text": FamilyProfile(acts=1.0, result_size=0)},
                checks=(),
                finished_at="2026-11-20T10:01:00Z",
            ),
        )

    def test_should_say_that_nothing_was_read(self):
        for record in (None, create_record(turns=(), acts=(), cut=True)):
            with self.subTest(record=record):
                # Act
                profile = profile_segment(create_reading(record, cost_usd=1.0))

                # Assert
                self.assertEqual(
                    profile,
                    RunProfiled(
                        run="r1",
                        segment=2,
                        reading="nothing",
                        families={},
                        checks=(),
                        finished_at="2026-11-20T10:01:00Z",
                    ),
                )

    def test_should_tell_the_reading_of_an_oversized_output_from_that_of_the_code(self):
        # Arrange
        record = create_record(
            turns=(create_turn(),),
            acts=(
                create_shell_act("git status", result="oversized", output_path="/client/o1.txt"),
                create_act("read", target="/client/o1.txt"),
                create_shell_act("git status", result="background", output_path="/client/b1.output"),
                create_act("read", target="/client/b1.output"),
            ),
        )

        # Act
        profile = profile_segment(create_reading(record, cost_usd=None))

        # Assert
        self.assertEqual(
            profile.families,
            {
                "repository_state": FamilyProfile(acts=2.0, result_size=0),
                "oversized_output": FamilyProfile(acts=1.0, result_size=0),
                "code_read": FamilyProfile(acts=1.0, result_size=0),
            },
        )
