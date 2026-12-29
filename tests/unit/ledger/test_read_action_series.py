import unittest
from datetime import UTC, datetime

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.read_action_series import read_action_series
from brigade.ledger.tick_action import TickAction
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.ledger.tick_action_passed import TickActionPassed
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.ledger.tick_action_unplanned import TickActionUnplanned
from brigade.ledger.wave_started import WaveStarted

LAUNCH = TickAction(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main")


def create_entry(minute: int, event: object) -> LedgerEntry:
    return LedgerEntry(instant=datetime(2026, 10, 19, 9, minute, tzinfo=UTC), event=event)


def fail_launch(minute: int, error: str = "fatal: already exists") -> LedgerEntry:
    return create_entry(
        minute,
        TickActionFailed(
            action="LaunchTask",
            project="shop",
            wave="shop_w1",
            task="S3",
            branch="main",
            error=error,
            names_its_object=True,
        ),
    )


def fail_rebase(minute: int, milestone: str) -> LedgerEntry:
    return create_entry(
        minute,
        TickActionFailed(
            action="RebaseMilestone", project="shop", milestone=milestone, error="no remote", names_its_object=True
        ),
    )


class ReadActionSeriesTest(unittest.TestCase):
    def test_should_count_the_failures_in_a_row_with_the_first_the_last_and_the_error_last_recorded(self):
        # Arrange
        entries = (fail_launch(0, "head 0123abc moved"), fail_launch(5, "head 9fe4d21 moved"))

        # Act
        series = read_action_series(entries)

        # Assert
        self.assertEqual(
            series,
            {
                LAUNCH: ActionSeries(
                    acted=LAUNCH,
                    project="shop",
                    error="head 9fe4d21 moved",
                    failures=2,
                    first=datetime(2026, 10, 19, 9, 0, tzinfo=UTC),
                    last=datetime(2026, 10, 19, 9, 5, tzinfo=UTC),
                )
            },
        )

    def test_should_count_from_one_again_on_another_error(self):
        # Arrange
        entries = (fail_launch(0), fail_launch(5), fail_launch(10, "fatal: not found"))

        # Act
        series = read_action_series(entries)[LAUNCH]

        # Assert
        self.assertEqual(series.failures, 1)
        self.assertEqual(series.first, datetime(2026, 10, 19, 9, 10, tzinfo=UTC))

    def test_should_count_from_one_again_once_the_action_passed_or_was_planned_no_more(self):
        # Arrange
        named = {"action": "LaunchTask", "project": "shop", "wave": "shop_w1", "task": "S3", "branch": "main"}
        for ending in [TickActionPassed(**named, failures=2), TickActionUnplanned(**named, failures=2)]:
            with self.subTest(ending.name):
                # Act
                series = read_action_series((fail_launch(0), fail_launch(5), create_entry(6, ending), fail_launch(10)))

                # Assert
                self.assertEqual(series[LAUNCH].failures, 1)

    def test_should_count_two_milestones_of_one_project_apart(self):
        # Arrange
        entries = (fail_rebase(0, "M1"), fail_rebase(1, "M2"), fail_rebase(5, "M1"))

        # Act
        series = read_action_series(entries)

        # Assert
        self.assertEqual(series[TickAction(action="RebaseMilestone", project="shop", milestone="M1")].failures, 2)
        self.assertEqual(series[TickAction(action="RebaseMilestone", project="shop", milestone="M2")].failures, 1)

    def test_should_count_for_no_action_a_failure_that_does_not_name_all_it_acts_on(self):
        # Arrange
        recorded_before = TickActionFailed(
            action="LaunchTask", project="shop", wave="shop_w1", task="S3", error="fatal: already exists"
        )

        # Act
        series = read_action_series((create_entry(0, recorded_before),))

        # Assert
        self.assertEqual(series, {})

    def test_should_hold_the_request_for_a_retry_until_the_next_failure(self):
        # Arrange
        request = create_entry(
            6,
            TickActionRetryRequested(action="LaunchTask", project="shop", wave="shop_w1", task="S3", branch="main"),
        )
        for case, entries, expected in [
            ("asked for", (fail_launch(0), request), True),
            ("failed since", (fail_launch(0), request, fail_launch(10)), False),
        ]:
            with self.subTest(case):
                # Act
                series = read_action_series(entries)[LAUNCH]

                # Assert
                self.assertEqual(series.retry_requested, expected)

    def test_should_read_no_series_from_a_request_whose_action_failed_no_more(self):
        # Arrange
        request = TickActionRetryRequested(action="LaunchStudy", study="health")

        # Act
        series = read_action_series((create_entry(0, request),))

        # Assert
        self.assertEqual(series, {})

    def test_should_read_the_project_of_an_action_naming_its_wave_alone_from_the_start_of_the_wave(self):
        # Arrange
        started = WaveStarted(wave="shop_w1", project="shop", tasks=("S3",))
        failed = TickActionFailed(action="CloseWave", wave="shop_w1", error="disk full", names_its_object=True)

        # Act
        series = read_action_series((create_entry(0, started), create_entry(1, failed)))

        # Assert
        self.assertEqual(series[TickAction(action="CloseWave", wave="shop_w1")].project, "shop")
