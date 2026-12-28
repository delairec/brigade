import dataclasses
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.ledger.append_event import append_event
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.tick_slept import TickSlept
from brigade.ledger.wave_started import WaveStarted
from brigade.system.parse_configuration import Configuration
from brigade.system.write_json_atomically import write_json_atomically
from brigade.tick.build_snapshot import ProjectFacts, Snapshot, TaskFacts, WaveFacts
from brigade.tick.end_full_tick import TickEnding, end_full_tick
from brigade.tick.last_cycle import LastCycle
from brigade.tick.open_full_tick import TickOpening
from brigade.tick.read_sleep_record import read_sleep_record
from brigade.tick.sleep_record import Awaited, DueInstant, Sleep, SleepRecord
from brigade.tick.start_full_tick import TickStart
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
OPENING = TickOpening(configuration=Configuration(), configuration_digest="d1g357", commands_run=4, known_entries=0)
START = TickStart(
    mains={"oak": "trunk", "shop": "main"},
    heads={"shop": {"main": "0123abc", "wip": "7654321"}},
)
NOTHING_LEFT = LastCycle(snapshot=Snapshot(now=NOW))
PARKED_WAVE = WaveFacts(
    project="shop",
    wave="shop_w1",
    base="main",
    tasks=(TaskFacts(name="S3", branch="feature/S3-task", last_action=NOW),),
    states={"S3": "parked"},
)
PARKED_TASK = LastCycle(snapshot=Snapshot(now=NOW, waves=(PARKED_WAVE,), projects=(ProjectFacts("shop", 4),)))
STALLED_TASK = LastCycle(
    snapshot=dataclasses.replace(
        PARKED_TASK.snapshot, waves=(dataclasses.replace(PARKED_WAVE, states={"S3": "verified"}),)
    )
)
REQUEUE = Awaited(act="brigade wave requeue shop_w1 S3", project="shop")


class EndFullTickTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths, now=NOW)

    def _write_record(self, record: SleepRecord) -> None:
        write_json_atomically(self.paths.sleep_record_file, record.to_document())

    def _read_record(self) -> SleepRecord:
        return read_sleep_record(self.paths.sleep_record_file)

    def test_should_fall_asleep_at_the_third_tick_with_nothing_left_keeping_what_the_watch_compares(self):
        # Arrange
        self._write_record(
            SleepRecord(ticks_with_nothing_left=2, ticks_at_rest=2, commands_run=4, woken_at="2026-12-28T10:00:00Z")
        )

        # Act
        end_full_tick(self.runtime, START, TickEnding(opening=OPENING, last_cycle=NOTHING_LEFT, disturbed=False))

        # Assert
        self.assertEqual(
            self._read_record(),
            SleepRecord(
                sleep=Sleep(since="2026-12-28T11:00:00Z", count=3, reason="nothing_left"),
                ticks_with_nothing_left=3,
                ticks_at_rest=3,
                last_full_tick="2026-12-28T11:00:00Z",
                commands_run=4,
                configuration_digest="d1g357",
                refs={"oak": {"trunk": None}, "shop": {"main": "0123abc"}},
            ),
        )
        self.assertEqual(
            list_recorded_events(self.paths.state_root), [TickSlept(count=3, reason="nothing_left", awaits=())]
        )

    def test_should_fall_asleep_at_the_twelfth_tick_awaiting_the_user_alone(self):
        # Arrange
        self._write_record(SleepRecord(ticks_at_rest=11, commands_run=4))

        # Act
        end_full_tick(self.runtime, START, TickEnding(opening=OPENING, last_cycle=PARKED_TASK, disturbed=False))

        # Assert
        self.assertEqual(
            self._read_record().sleep,
            Sleep(since="2026-12-28T11:00:00Z", count=12, reason="user_alone", awaits=(REQUEUE,)),
        )
        self.assertEqual(
            list_recorded_events(self.paths.state_root),
            [TickSlept(count=12, reason="user_alone", awaits=("brigade wave requeue shop_w1 S3",))],
        )

    def test_should_stay_awake_one_tick_before_either_count(self):
        # Arrange
        rows = [
            (SleepRecord(ticks_with_nothing_left=1, ticks_at_rest=1, commands_run=4), NOTHING_LEFT),
            (SleepRecord(ticks_at_rest=10, commands_run=4), PARKED_TASK),
        ]
        for record, last_cycle in rows:
            with self.subTest(record=record):
                # Arrange
                self._write_record(record)

                # Act
                end_full_tick(self.runtime, START, TickEnding(opening=OPENING, last_cycle=last_cycle, disturbed=False))

                # Assert
                self.assertEqual(self._read_record().sleep, None)

    def test_should_start_both_counts_again_on_a_disturbance(self):
        # Arrange
        rows = [
            ("an account that does not answer", SleepRecord(ticks_at_rest=11, commands_run=4), True),
            ("a command run meanwhile", SleepRecord(ticks_at_rest=11, commands_run=5), False),
        ]
        for name, record, disturbed in rows:
            with self.subTest(name):
                # Arrange
                self._write_record(record)

                # Act
                end_full_tick(
                    self.runtime, START, TickEnding(opening=OPENING, last_cycle=NOTHING_LEFT, disturbed=disturbed)
                )

                # Assert
                self.assertEqual(self._read_record().ticks_at_rest, 0)

    def test_should_start_both_counts_again_on_what_the_ledger_holds_and_the_tick_did_not_read(self):
        # Arrange
        dismissed = NoticeDismissed(notice="n1")
        started = WaveStarted(wave="shop_w9", project="shop", tasks=("S9",))
        rows = [
            ("a fact recorded meanwhile", dismissed, OPENING),
            ("an open wave the tick could not read", started, dataclasses.replace(OPENING, known_entries=2)),
        ]
        for name, event, opening in rows:
            with self.subTest(name):
                # Arrange
                self._write_record(SleepRecord(ticks_at_rest=11, commands_run=4))
                append_event(self.paths, NOW, event)

                # Act
                end_full_tick(
                    self.runtime, START, TickEnding(opening=opening, last_cycle=NOTHING_LEFT, disturbed=False)
                )

                # Assert
                self.assertEqual(self._read_record().ticks_at_rest, 0)

    def test_should_keep_the_instant_of_a_stall_no_signal_names_yet(self):
        # Arrange
        signalled = InboxRecorded(fingerprint="stall:shop:shop_w1:S3", kind="stall", project="shop")

        # Act
        end_full_tick(self.runtime, START, TickEnding(opening=OPENING, last_cycle=STALLED_TASK, disturbed=False))
        unsignalled = self._read_record().due_instants
        append_event(self.paths, NOW, signalled)
        end_full_tick(self.runtime, START, TickEnding(opening=OPENING, last_cycle=STALLED_TASK, disturbed=False))

        # Assert
        self.assertEqual(unsignalled, (DueInstant(what="@TASK.S3 of shop_w1 stalls", at="2026-12-28T12:00:00Z"),))
        self.assertEqual(self._read_record().due_instants, ())
