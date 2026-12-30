import json

from tests.cli.temporary_machine import CLONE_ENTRY_POINT
from tests.cli.wave_tick_test_case import MILESTONE_BRANCH, MILESTONE_BRANCH_CUT, TASK_BRANCH, LaunchingTickTestCase

S3_ALONE_IN_ITS_WAVE = (
    '{"schema_version": 2, "ts": "2026-10-13T09:00:00Z", "event": "wave.started", "wave": "shop_w1",'
    f' "project": "shop", "branch": "{MILESTONE_BRANCH}", "tasks": ["S3"]}}\n'
)


class TickOfAnActionOnHoldTest(LaunchingTickTestCase):
    def setUp(self):
        super().setUp()
        (self.state / "ledger" / "2026-10.jsonl").write_text(MILESTONE_BRANCH_CUT + S3_ALONE_IN_ITS_WAVE)
        self.project.run_git("branch", TASK_BRANCH, MILESTONE_BRANCH)
        self.obstacle = self.project.path / ".brigade" / "worktrees"
        self.obstacle.parent.mkdir(exist_ok=True)
        self.obstacle.write_text("a file where the worktrees go")
        self.run_tick("--once")
        self.run_tick("--once")
        self.run_tick("--once")

    def tick(self) -> dict:
        return json.loads(self.run_tick("--once", "--json").stdout)

    def list_signals(self, *options: str) -> list[dict]:
        completed = self.machine.run_brigade(CLONE_ENTRY_POINT, "inbox", "list", "--json", *options)
        return json.loads(completed.stdout)["signals"]

    def request_the_retry(self) -> None:
        self.machine.run_brigade(CLONE_ENTRY_POINT, "inbox", "retry", self.list_signals()[0]["id"])

    def test_should_apply_the_action_no_more_after_three_ticks_that_failed_it_and_tell_it_in_one_signal(self):
        # Act
        fourth = self.tick()

        # Assert
        self.assertEqual(fourth["actions_failed"], 0)
        (signal,) = self.list_signals()
        self.assertEqual(signal["kind"], "action_on_hold")
        self.assertEqual(signal["on_hold"]["action"], "LaunchTask")
        self.assertEqual(signal["on_hold"]["task"], "S3")
        self.assertEqual(signal["on_hold"]["failures"], 3)

    def test_should_apply_the_action_once_after_the_request_for_its_retry(self):
        # Arrange
        self.request_the_retry()

        # Act
        retrying = self.tick()

        # Assert
        self.assertEqual(retrying["actions_failed"], 1)
        self.assertEqual(self.tick()["actions_failed"], 0)
        (signal,) = self.list_signals()
        self.assertEqual(signal["on_hold"]["failures"], 4)

    def test_should_dismiss_the_signal_once_the_cause_is_removed_and_the_retry_passes(self):
        # Arrange
        self.obstacle.unlink()
        self.request_the_retry()

        # Act
        passing = self.tick()

        # Assert
        self.assertEqual(passing["actions_failed"], 0)
        self.assertTrue(self.worktree.is_dir())
        self.assertEqual(self.list_signals(), [])
        (signal,) = self.list_signals("--all")
        self.assertEqual(signal["status"], "dismissed")
