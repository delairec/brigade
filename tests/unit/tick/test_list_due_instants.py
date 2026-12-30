import unittest
from datetime import UTC, datetime

from brigade.ledger.action_series import ActionSeries
from brigade.tick.build_snapshot import Snapshot, TaskFacts, WaveFacts
from brigade.tick.list_due_instants import list_due_instants
from brigade.tick.sleep_record import DueInstant
from brigade.waves.read_wave_pause import WavePause
from tests.unit.tick.fail_launch import LAUNCH_OF_S3

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
HALF_AN_HOUR_AGO = datetime(2026, 10, 6, 11, 30, tzinfo=UTC)
TWO_HOURS_AGO = datetime(2026, 10, 6, 10, 0, tzinfo=UTC)
IN_TWO_HOURS = datetime(2026, 10, 6, 14, 0, tzinfo=UTC)
NO_SIGNAL = frozenset()
NOTHING_ON_HOLD = ()


def create_snapshot(state: str, last_action: datetime | None, pause: WavePause | None = None) -> Snapshot:
    task = TaskFacts(name="S3", branch="feature/S3-task", last_action=last_action)
    wave = WaveFacts(project="shop", wave="shop_w1", tasks=(task,), states={"S3": state}, pause=pause)
    return Snapshot(now=NOW, waves=(wave,), stall_after=60)


class ListDueInstantsTest(unittest.TestCase):
    def test_should_name_the_instant_a_task_passes_the_delay_of_a_stall(self):
        # Act
        due = list_due_instants(create_snapshot("verified", HALF_AN_HOUR_AGO), NO_SIGNAL, NOTHING_ON_HOLD)

        # Assert
        self.assertEqual(due, (DueInstant(what="@TASK.S3 of shop_w1 stalls", at="2026-10-06T12:30:00Z"),))

    def test_should_name_the_instant_a_wave_blocked_on_the_quota_resumes(self):
        # Arrange
        blocked = WavePause(reason="quota", resume_at=IN_TWO_HOURS)

        # Act
        due = list_due_instants(create_snapshot("running", HALF_AN_HOUR_AGO, blocked), NO_SIGNAL, NOTHING_ON_HOLD)

        # Assert
        self.assertEqual(due, (DueInstant(what="the wave shop_w1 resumes", at="2026-10-06T14:00:00Z"),))

    def test_should_name_no_stall_already_passed_signalled_or_of_a_settled_task(self):
        # Arrange
        parked = WavePause(reason="client_login", resume_at=None)
        rows = [
            ("already passed", create_snapshot("verified", TWO_HOURS_AGO, parked), NO_SIGNAL),
            (
                "already signalled",
                create_snapshot("verified", HALF_AN_HOUR_AGO),
                frozenset({"stall:shop:shop_w1:S3"}),
            ),
            ("settled", create_snapshot("merged", HALF_AN_HOUR_AGO), NO_SIGNAL),
            ("never acted on", create_snapshot("queued", None), NO_SIGNAL),
        ]
        for name, snapshot, signalled in rows:
            with self.subTest(name):
                # Act
                due = list_due_instants(snapshot, signalled, NOTHING_ON_HOLD)

                # Assert
                self.assertEqual(due, ())

    def test_should_name_the_next_retry_of_an_action_on_hold_and_no_stall_of_its_task(self):
        # Arrange
        on_hold = ActionSeries(
            acted=LAUNCH_OF_S3,
            project="shop",
            error="fatal: already exists",
            failures=3,
            first=TWO_HOURS_AGO,
            last=HALF_AN_HOUR_AGO,
        )

        # Act
        due = list_due_instants(create_snapshot("verified", HALF_AN_HOUR_AGO), NO_SIGNAL, (on_hold,))

        # Assert
        self.assertEqual(
            due,
            (
                DueInstant(
                    what="the retry to launch task on project shop, wave shop_w1, task S3, branch main",
                    at="2026-10-06T12:30:00Z",
                ),
            ),
        )
