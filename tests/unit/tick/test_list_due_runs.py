import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.tick_action import TickAction
from brigade.tick.list_due_runs import list_due_runs
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.tick.create_registry_runtime import create_registry_paths, create_registry_runtime
from tests.unit.tick.fail_launch import create_failure

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
HALF_AN_HOUR_AGO = datetime(2026, 12, 28, 10, 30, tzinfo=UTC)
AN_HOUR_AGO = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
TWO_HOURS_AGO = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
NO_HEADS = {}
NOTHING_RECORDED = ()
HOURLY_ORDER = (("RECIPE", "audit"), ("PROJECT", "@PROJECT.shop"), ("EVERY", "1h"), ("STATUS", "active"))
HOURLY_STUDY = (
    ("SLOT", "report"),
    ("EVERY", "1h"),
    ("OUTPUT", "file:/srv/health.md"),
    ("ANSWER", "ANSWER"),
    ("STATUS", "active"),
)
REGISTRY = {"STUDY": {"health": HOURLY_STUDY}, "ORDER": {"sweep": HOURLY_ORDER}}


def record_starts(instant: datetime) -> tuple[LedgerEntry, ...]:
    return (
        LedgerEntry(instant=instant, event=OrderStarted(project="shop", order="health", kind="study", run="r1")),
        LedgerEntry(instant=instant, event=OrderStarted(project="shop", order="sweep", kind="audit", run="r2")),
    )


class ListDueRunsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_should_name_each_study_and_order_whose_schedule_is_due(self):
        # Arrange
        runtime = create_registry_runtime(create_registry_paths(self.root), REGISTRY, BranchReaderDouble(NO_HEADS), NOW)
        for name, entries, expected in [
            ("never started", NOTHING_RECORDED, ("@STUDY.health is due", "@ORDER.sweep is due")),
            ("due again", record_starts(TWO_HOURS_AGO), ("@STUDY.health is due", "@ORDER.sweep is due")),
            ("not due yet", record_starts(HALF_AN_HOUR_AGO), ()),
        ]:
            with self.subTest(name):
                # Act
                due = list_due_runs(runtime, entries)

                # Assert
                self.assertEqual(due, expected)

    def test_should_name_no_study_and_no_order_whose_launch_is_on_hold_until_its_next_retry(self):
        # Arrange
        runtime = create_registry_runtime(create_registry_paths(self.root), REGISTRY, BranchReaderDouble(NO_HEADS), NOW)
        study = create_failure(TickAction(action="LaunchStudy", study="health"))
        order = create_failure(TickAction(action="LaunchOrder", order="sweep"))
        rows = [
            ("within the hour", HALF_AN_HOUR_AGO, ()),
            ("an hour after", AN_HOUR_AGO, ("@STUDY.health is due", "@ORDER.sweep is due")),
        ]
        for case, failed_at, expected in rows:
            with self.subTest(case):
                # Arrange
                failures = (LedgerEntry(failed_at, study), LedgerEntry(failed_at, order)) * 3

                # Act
                due = list_due_runs(runtime, failures)

                # Assert
                self.assertEqual(due, expected)

    def test_should_name_nothing_on_a_machine_without_a_registry(self):
        # Arrange
        runtime = create_test_runtime(create_test_paths(self.root))

        # Act
        due = list_due_runs(runtime, NOTHING_RECORDED)

        # Assert
        self.assertEqual(due, ())
