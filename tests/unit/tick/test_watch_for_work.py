import dataclasses
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.tick_watch_failed import TickWatchFailed
from brigade.ledger.tick_woken import TickWoken
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import DueInstant, Sleep, SleepRecord
from brigade.tick.watch_for_work import watch_for_work
from tests.unit.branch_reader_double import BranchReaderDouble
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events
from tests.unit.tick.create_registry_runtime import create_registry_paths, create_registry_runtime

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
FIVE_MINUTES_LATER = datetime(2026, 12, 28, 11, 5, tzinfo=UTC)
REGISTRY = {
    "PROJECT": {
        "oak": (("PATH", "/srv/oak"), ("MAIN", "main"), ("FORGE", "github")),
        "shop": (("PATH", "/srv/shop"), ("MAIN", "main"), ("FORGE", "none")),
    }
}
HOURLY_STUDY = (
    ("SLOT", "report"),
    ("EVERY", "1h"),
    ("OUTPUT", "file:/srv/health.md"),
    ("ANSWER", "ANSWER"),
    ("STATUS", "active"),
)
REFS = {"oak": {"main": "0123abc"}, "shop": {"main": "fedcba9", "fix/S3-task": None}}
QUIET_HEADS = {"/srv/oak": {"main": "0123abc"}, "/srv/shop": {"main": "fedcba9"}}
ASLEEP = SleepRecord(
    sleep=Sleep(since="2026-12-28T10:00:00Z", count=3, reason="nothing_left"),
    last_full_tick="2026-12-28T10:00:00Z",
    refs=REFS,
)


class WatchForWorkTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _watch(self, record: SleepRecord, heads: dict, now: datetime = NOW, registry: dict = REGISTRY) -> bool:
        runtime = create_registry_runtime(create_registry_paths(self.root), registry, BranchReaderDouble(heads), now)
        write_json_atomically(runtime.paths.sleep_record_file, record.to_document())
        return watch_for_work(runtime, record, lambda: lambda project, key: {})

    def _read_record(self) -> SleepRecord:
        return read_sleep_record(create_test_paths(self.root).sleep_record_file)

    def _list_events(self) -> list:
        return list_recorded_events(create_test_paths(self.root).state_root)

    def test_should_leave_the_tick_asleep_when_nothing_moved(self):
        # Act
        woke = self._watch(ASLEEP, QUIET_HEADS)

        # Assert
        self.assertEqual(woke, False)
        self.assertEqual(self._read_record(), dataclasses.replace(ASLEEP, last_watch="2026-12-28T11:00:00Z"))
        self.assertEqual(self._list_events(), [])

    def test_should_leave_the_tick_asleep_on_a_machine_without_a_registry(self):
        # Arrange
        runtime = create_test_runtime(create_test_paths(self.root), now=NOW)
        record = dataclasses.replace(ASLEEP, refs={})

        # Act
        woke = watch_for_work(runtime, record, lambda: lambda project, key: {})

        # Assert
        self.assertEqual(woke, False)

    def test_should_wake_the_tick_and_record_what_woke_it(self):
        # Arrange
        due = DueInstant(what="the wave shop_w1 resumes", at="2026-12-28T11:00:00Z")
        due_study = {**REGISTRY, "STUDY": {"health": HOURLY_STUDY}}
        rows = [
            (
                "a ref moved on a forge",
                ASLEEP,
                {**QUIET_HEADS, "/srv/oak": {"main": "7654321"}},
                REGISTRY,
                TickWoken(cause="ref", detail="main of oak moved"),
            ),
            (
                "a ref gone from a forge",
                ASLEEP,
                {**QUIET_HEADS, "/srv/oak": {}},
                REGISTRY,
                TickWoken(cause="ref", detail="main of oak is gone"),
            ),
            (
                "a ref appeared in a clone",
                ASLEEP,
                {**QUIET_HEADS, "/srv/shop": {"main": "fedcba9", "fix/S3-task": "7654321"}},
                REGISTRY,
                TickWoken(cause="ref", detail="fix/S3-task of shop appeared"),
            ),
            (
                "a due time passed",
                dataclasses.replace(ASLEEP, due_instants=(due,)),
                QUIET_HEADS,
                REGISTRY,
                TickWoken(cause="due_time", detail="the wave shop_w1 resumes"),
            ),
            (
                "a due study",
                ASLEEP,
                QUIET_HEADS,
                due_study,
                TickWoken(cause="due_time", detail="@STUDY.health is due"),
            ),
            (
                "a changed configuration",
                dataclasses.replace(ASLEEP, configuration_digest="d1g357"),
                QUIET_HEADS,
                REGISTRY,
                TickWoken(cause="config.toml", detail=None),
            ),
            (
                "a day without a full tick",
                dataclasses.replace(ASLEEP, last_full_tick="2026-12-27T11:00:00Z"),
                QUIET_HEADS,
                REGISTRY,
                TickWoken(cause="day", detail=None),
            ),
        ]
        for name, record, heads, registry, expected in rows:
            with self.subTest(name):
                # Act
                woke = self._watch(record, heads, registry=registry)

                # Assert
                self.assertEqual(woke, True)
                self.assertEqual(self._read_record().sleep, None)
                self.assertEqual(self._list_events()[-1], expected)

    def test_should_stay_asleep_before_a_due_time(self):
        # Arrange
        due = DueInstant(what="the wave shop_w1 resumes", at="2026-12-28T11:00:01Z")

        # Act
        woke = self._watch(dataclasses.replace(ASLEEP, due_instants=(due,)), QUIET_HEADS)

        # Assert
        self.assertEqual(woke, False)

    def test_should_record_once_over_two_firings_the_project_it_cannot_read_and_wake_nothing_for_it(self):
        # Arrange
        heads = {"/srv/shop": {"main": "fedcba9"}}

        # Act
        first = self._watch(ASLEEP, heads)
        second = self._watch(self._read_record(), heads, now=FIVE_MINUTES_LATER)

        # Assert
        self.assertEqual(first, False)
        self.assertEqual(second, False)
        self.assertEqual(self._list_events(), [TickWatchFailed(project="oak", error="/srv/oak does not answer")])

    def test_should_wake_on_the_other_project_then_on_the_project_read_again(self):
        # Arrange
        rows = [
            ({"/srv/shop": {"main": "7654321"}}, TickWoken(cause="ref", detail="main of shop moved")),
            (
                {"/srv/oak": {"main": "7654321"}, "/srv/shop": {"main": "fedcba9"}},
                TickWoken(cause="ref", detail="main of oak moved"),
            ),
        ]
        for heads, expected in rows:
            with self.subTest(expected=expected):
                # Act
                self._watch(ASLEEP, heads)

                # Assert
                self.assertEqual(self._list_events()[-1], expected)
