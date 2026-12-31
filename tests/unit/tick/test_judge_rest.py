import dataclasses
import unittest
from datetime import UTC, datetime

from brigade.ledger.action_series import ActionSeries
from brigade.ledger.tick_action import TickAction
from brigade.orders.is_order_due import OrderFacts
from brigade.orders.live_order_run import LiveOrderRun
from brigade.studies.read_live_study_runs import LiveStudyRun
from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts
from brigade.tick.actions import LaunchTask, RebaseMilestone, RebaseTask, RunPreflight
from brigade.tick.build_snapshot import (
    BlockedRun,
    LiveRun,
    MilestoneFacts,
    ProjectFacts,
    RecordedVerdict,
    Snapshot,
    TaskFacts,
    WaveFacts,
)
from brigade.tick.head_proof import HeadProof, HoldingHead
from brigade.tick.judge_rest import RestReading, judge_rest
from brigade.tick.last_cycle import HeldAction, LastCycle
from brigade.tick.plan_to_merge import PlanToMerge
from brigade.tick.rest import Rest
from brigade.tick.sleep_record import Awaited
from brigade.tick.study_facts import StudyFacts
from brigade.waves.read_wave_pause import WavePause

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
AN_HOUR_AGO = datetime(2026, 10, 6, 11, 0, tzinfo=UTC)
IN_TWO_HOURS = datetime(2026, 10, 6, 14, 0, tzinfo=UTC)
HEAD = "0123abc"
SHOP = ProjectFacts(name="shop", slots=4)
SHOP_WITHOUT_SLOTS = ProjectFacts(name="shop", slots=0)
SHOP_WITHOUT_AUTO_MERGE = ProjectFacts(name="shop", slots=4, auto_merge="none")
PASSED = PullRequestFacts(
    number=7,
    state="open",
    checks=(CheckConclusion(name="tests", conclusion="success"),),
    review=None,
    behind=False,
    head=HEAD,
    base="main",
    updated_at=AN_HOUR_AGO,
)
PENDING = dataclasses.replace(PASSED, checks=(CheckConclusion(name="tests", conclusion="pending"),))
AWAITED = dataclasses.replace(PASSED, checks=(CheckConclusion(name="tests", conclusion="awaited"),))
NEVER_STARTED = dataclasses.replace(PASSED, checks=(CheckConclusion(name="tests", conclusion="not_started"),))
FAILED = dataclasses.replace(PASSED, checks=(CheckConclusion(name="tests", conclusion="failure"),))
READY_TASK = TaskFacts(
    name="S3",
    branch="feature/S3-task",
    pull_request=PASSED,
    verdict=RecordedVerdict(head=HEAD, verdict="pass"),
    reported=True,
)
PASSED_BESIDE_A_NEUTRAL_CHECK = dataclasses.replace(
    PASSED,
    checks=(
        CheckConclusion(name="tests", conclusion="success"),
        CheckConclusion(name="code-scanning", conclusion="neutral"),
    ),
)
QUEUED_TASK = TaskFacts(name="S4", branch="feature/S4-task", after=("S3",))
MERGE_OF_7 = Awaited(act="the merge of pull request 7 of shop", project="shop", pull_request=7)
LAUNCH_S3 = LaunchTask(
    project="shop", wave="shop_w1", branch="main", task="S3", task_branch="feature/S3-task", pull_request_checks=None
)
REBASE_S3 = RebaseTask(
    project="shop",
    wave="shop_w1",
    branch="main",
    task="S3",
    task_branch="feature/S3-task",
    pr=7,
    worktree="/w/S3",
    head=HEAD,
    holds_uncommitted_changes=False,
)
REBASE_M4 = RebaseMilestone(project="shop", milestone="M4", branch="integration/tides")
RED_MAIN = HoldingHead(branch="main", proof=HeadProof(commit="fedcba9", state="red", failed_commands=("make",)))
BLOCKED_MAIN = HoldingHead(branch="main", proof=HeadProof(commit="fedcba9", state="blocked", failed_commands=("lint",)))
PENDING_MAIN = HoldingHead(branch="main", proof=HeadProof(commit="fedcba9", state="pending", failed_commands=()))
HOLD_OF_S3 = "main is red at fedcba9, `make` failed, which holds @TASK.S3 of shop"
HOLD_OF_M4 = "main is red at fedcba9, `make` failed, which holds integration/tides of shop"
MILESTONE = MilestoneFacts(
    project="shop", milestone="M4", branch="integration/tides", opened_pull_request=7, pull_request=PASSED
)
WEEKLY_STUDY = StudyFacts(
    name="health", slot="none", every="mon@09:00", status="active", last_started=None, parked=False
)


def create_wave(tasks: tuple[TaskFacts, ...], states: dict, pause: WavePause | None = None) -> WaveFacts:
    return WaveFacts(project="shop", wave="shop_w1", base="main", tasks=tasks, states=states, pause=pause)


def create_reading(
    waves: tuple[WaveFacts, ...] = (), actions: tuple = (), held: tuple[HeldAction, ...] = (), **facts
) -> RestReading:
    snapshot = Snapshot(**{"now": NOW, "waves": waves, "projects": (SHOP,), **facts})
    return RestReading(last_cycle=LastCycle(snapshot=snapshot, actions=actions, held=held))


READY_WAVE = create_wave((READY_TASK,), {"S3": "verified"})


class JudgeRestWithNothingLeftTest(unittest.TestCase):
    def test_should_find_nothing_left_with_no_open_wave_and_no_open_pull_request(self):
        # Arrange
        closed_unmerged = dataclasses.replace(MILESTONE, pull_request=dataclasses.replace(PASSED, state="closed"))
        cut_alone = dataclasses.replace(MILESTONE, opened_pull_request=None, pull_request=None)
        for milestones in [(), (closed_unmerged,), (cut_alone,)]:
            with self.subTest(milestones=milestones):
                # Act
                rest = judge_rest(create_reading(milestones=milestones))

                # Assert
                self.assertEqual(rest, Rest(state="nothing_left"))

    def test_should_name_the_merge_of_a_milestone_off_the_forge_with_nothing_left(self):
        # Arrange
        merge = "git -C /srv/shop merge integration/tides"
        delivered = MilestoneFacts(
            project="shop", milestone="M4", branch="integration/tides", merge_command=merge, merged_into_main=False
        )

        # Act
        rest = judge_rest(create_reading(milestones=(delivered,)))

        # Assert
        self.assertEqual(rest, Rest(state="nothing_left", awaits=(Awaited(act=merge, project="shop"),)))

    def test_should_name_the_merge_of_a_plan_off_the_forge_with_nothing_left(self):
        # Arrange
        merge = "git -C /srv/shop merge plan/shop_r1"

        # Act
        rest = judge_rest(create_reading(plans_to_merge=(PlanToMerge(project="shop", merge_command=merge),)))

        # Assert
        self.assertEqual(
            rest,
            Rest(
                state="nothing_left",
                awaits=(Awaited(act="git -C /srv/shop merge plan/shop_r1", project="shop"),),
            ),
        )


class JudgeRestAwaitingTheUserAloneTest(unittest.TestCase):
    def test_should_name_the_act_each_open_wave_waits_for(self):
        # Arrange
        delivered_off_the_forge = TaskFacts(
            name="S3",
            branch="feature/S3-task",
            preflighted_head=HEAD,
            delivered_head=HEAD,
            verdict=RecordedVerdict(head=HEAD, verdict="pass"),
            merge_command="git -C /srv/shop merge feature/S3-task",
        )
        rows = [
            ("a pull request ready", READY_WAVE, (MERGE_OF_7,)),
            (
                "a plain git merge",
                create_wave((delivered_off_the_forge,), {"S3": "verified"}),
                (Awaited(act="git -C /srv/shop merge feature/S3-task", project="shop"),),
            ),
            (
                "a parked task beside a merged one",
                create_wave((READY_TASK, QUEUED_TASK), {"S3": "merged", "S4": "parked"}),
                (Awaited(act="brigade wave requeue shop_w1 S4", project="shop"),),
            ),
            (
                "a task queued after a parked one",
                create_wave((READY_TASK, QUEUED_TASK), {"S3": "parked"}),
                (
                    Awaited(act="brigade wave requeue shop_w1 S3", project="shop"),
                    Awaited(act="@TASK.S4 of shop_w1 is queued: after S3", project="shop"),
                ),
            ),
            (
                "a parked wave holding a pull request ready",
                create_wave((READY_TASK,), {"S3": "verified"}, WavePause(reason="client_login", resume_at=None)),
                (Awaited(act="brigade wave resume shop_w1", project="shop"), MERGE_OF_7),
            ),
            (
                "a wave blocked on the quota",
                create_wave((QUEUED_TASK,), {}, WavePause(reason="quota", resume_at=IN_TWO_HOURS)),
                (Awaited(act="the wave shop_w1 resumes at 2026-10-06T14:00:00Z", project="shop"),),
            ),
        ]
        for name, wave, awaits in rows:
            with self.subTest(name):
                # Act
                rest = judge_rest(create_reading(waves=(wave,)))

                # Assert
                self.assertEqual(rest, Rest(state="user_alone", awaits=awaits))

    def test_should_name_the_act_each_open_pull_request_of_a_milestone_waits_for(self):
        # Arrange
        blocked = dataclasses.replace(
            MILESTONE, behind_main=True, blocked_rebase=BlockedRun(run="r1", question="Which side wins?")
        )
        beside_a_neutral_check = dataclasses.replace(MILESTONE, pull_request=PASSED_BESIDE_A_NEUTRAL_CHECK)
        question = "an answer on the rebase of integration/tides: Which side wins?"
        rows = [
            ("its checks passed", MILESTONE, (MERGE_OF_7,)),
            ("a check concluded neutral", beside_a_neutral_check, (MERGE_OF_7,)),
            ("a rebase blocked on a question", blocked, (Awaited(act=question, project="shop"),)),
        ]
        for name, milestone, awaits in rows:
            with self.subTest(name):
                # Act
                rest = judge_rest(create_reading(milestones=(milestone,)))

                # Assert
                self.assertEqual(rest, Rest(state="user_alone", awaits=awaits))

    def test_should_rest_on_an_act_a_red_head_held_at_the_tick_before(self):
        # Arrange
        queued = create_wave((TaskFacts(name="S3", branch="feature/S3-task"),), {})
        behind = dataclasses.replace(READY_TASK, pull_request=dataclasses.replace(PASSED, behind=True))
        behind_main = dataclasses.replace(MILESTONE, behind_main=True)
        rows = [
            ({"waves": (queued,)}, LAUNCH_S3, HOLD_OF_S3),
            ({"waves": (create_wave((behind,), {"S3": "verified"}),)}, REBASE_S3, HOLD_OF_S3),
            ({"milestones": (behind_main,)}, REBASE_M4, HOLD_OF_M4),
        ]
        for facts, action, hold in rows:
            with self.subTest(action=action):
                # Arrange
                reading = create_reading(
                    actions=(action,), held=(HeldAction(action=action, held_by=RED_MAIN),), **facts
                )

                # Act
                rest = judge_rest(dataclasses.replace(reading, previous_holds=frozenset({hold})))

                # Assert
                self.assertEqual(
                    rest, Rest(state="user_alone", awaits=(Awaited(act=hold, project="shop"),), holds=(hold,))
                )


def create_series(**named) -> ActionSeries:
    return ActionSeries(
        acted=TickAction(**named), project="shop", error="no answer", failures=3, first=AN_HOUR_AGO, last=NOW
    )


def await_retry(described: str) -> Awaited:
    return Awaited(act=f"the retry to {described} at 2026-10-06T13:00:00Z, on hold after 3 failures", project="shop")


class JudgeRestOnActionsOnHoldTest(unittest.TestCase):
    def test_should_await_the_retry_of_an_action_on_hold_as_the_user_is_awaited(self):
        # Arrange
        launch = create_series(action="LaunchTask", project="shop", wave="shop_w1", task="S3")
        merge = create_series(action="MergePullRequest", project="shop", wave="shop_w1", task="S3")
        rebase = create_series(action="RebaseMilestone", project="shop", milestone="M4")
        close = create_series(action="CloseWave", wave="shop_w1")
        held_task = TaskFacts(name="S3", branch="feature/S3-task", launch_hold="its launch failed 3 times in a row")
        behind = dataclasses.replace(MILESTONE, behind_main=True)
        rows = [
            (
                "a launch",
                {"waves": (create_wave((held_task,), {}),)},
                launch,
                (await_retry("launch task on project shop, wave shop_w1, task S3"),),
            ),
            (
                "a merge",
                {
                    "waves": (
                        create_wave(
                            (dataclasses.replace(READY_TASK, reported=False, verdict=None),), {"S3": "verified"}
                        ),
                    )
                },
                merge,
                (await_retry("merge pull request on project shop, wave shop_w1, task S3"),),
            ),
            (
                "the rebase of a milestone",
                {"milestones": (behind,)},
                rebase,
                (await_retry("rebase milestone on project shop, milestone M4"),),
            ),
            (
                "the close of a wave merged whole",
                {"waves": (create_wave((READY_TASK,), {"S3": "merged"}),)},
                close,
                (await_retry("close wave on wave shop_w1"),),
            ),
            (
                "an act of the user beside it",
                {"waves": (READY_WAVE,)},
                rebase,
                (MERGE_OF_7, await_retry("rebase milestone on project shop, milestone M4")),
            ),
        ]
        for name, facts, on_hold, awaits in rows:
            with self.subTest(name):
                # Arrange
                reading = create_reading(**facts)
                last_cycle = dataclasses.replace(reading.last_cycle, on_hold=(on_hold,))

                # Act
                rest = judge_rest(dataclasses.replace(reading, last_cycle=last_cycle))

                # Assert
                self.assertEqual(rest, Rest(state="user_alone", awaits=awaits))

    def test_should_keep_the_tick_awake_on_no_due_study_or_order_whose_launch_is_on_hold(self):
        # Arrange
        due_order = OrderFacts(name="sweep", every="1h", status="active", last_started=None, parked=False)
        study = create_series(action="LaunchStudy", study="health")
        order = create_series(action="LaunchOrder", order="sweep")
        rows = [
            ("a study", {"studies": (WEEKLY_STUDY,)}, study, await_retry("launch study on study health")),
            ("an order", {"orders": (due_order,)}, order, await_retry("launch order on order sweep")),
        ]
        for name, facts, on_hold, awaited in rows:
            with self.subTest(name):
                # Arrange
                reading = create_reading(**facts)
                last_cycle = dataclasses.replace(reading.last_cycle, on_hold=(on_hold,))

                # Act
                rest = judge_rest(dataclasses.replace(reading, last_cycle=last_cycle))

                # Assert
                self.assertEqual(rest, Rest(state="nothing_left", awaits=(awaited,)))


class JudgeRestKeptAwakeTest(unittest.TestCase):
    def test_should_keep_the_tick_awake_on_an_act_of_brigade_or_of_a_machine(self):
        # Arrange
        live_run = LiveRun(run="r1", slot="build", worktree="/w/S3")
        due_order = OrderFacts(name="audit", every="mon@09:00", status="active", last_started=None, parked=False)
        live_order = LiveOrderRun(order="audit", run="r2", recipe="audit", started=AN_HOUR_AGO, max_wall=60)
        preflight = RunPreflight(
            project="shop", wave="shop_w1", branch="main", task="S3", task_branch="feature/S3-task", pr=7
        )
        behind = dataclasses.replace(READY_TASK, pull_request=dataclasses.replace(PASSED, behind=True))
        failing = dataclasses.replace(READY_TASK, pull_request=FAILED)
        without_checks = dataclasses.replace(
            READY_TASK, pull_request=dataclasses.replace(PASSED, checks=(), updated_at=NOW)
        )
        delivered = TaskFacts(
            name="S3",
            branch="feature/S3-task",
            preflighted_head=HEAD,
            delivered_head=HEAD,
            verdict=RecordedVerdict(head=HEAD, verdict="pass"),
        )
        moved = dataclasses.replace(delivered, delivered_head="7654321", merge_command="git merge feature/S3-task")
        rows = [
            ("a live run", create_reading(projects=(dataclasses.replace(SHOP, live_runs=(live_run,)),))),
            ("a live study", create_reading(live_study_runs=(LiveStudyRun(study="health", run="r3"),))),
            ("a live order", create_reading(live_order_runs=(live_order,))),
            ("an act of brigade left to apply", create_reading(waves=(READY_WAVE,), actions=(preflight,))),
            (
                "a run held by the slots",
                create_reading(
                    waves=(create_wave((TaskFacts(name="S3", branch="feature/S3-task"),), {}),),
                    projects=(SHOP_WITHOUT_SLOTS,),
                ),
            ),
            (
                "a pending check on a task",
                create_reading(
                    waves=(create_wave((dataclasses.replace(READY_TASK, pull_request=PENDING),), {"S3": "pr_open"}),)
                ),
            ),
            (
                "a required check awaited on a task",
                create_reading(
                    waves=(create_wave((dataclasses.replace(READY_TASK, pull_request=AWAITED),), {"S3": "pr_open"}),)
                ),
            ),
            (
                "a required check that never started on a milestone",
                create_reading(milestones=(dataclasses.replace(MILESTONE, pull_request=NEVER_STARTED),)),
            ),
            (
                "a pending check on a task of a parked wave",
                create_reading(
                    waves=(
                        create_wave(
                            (dataclasses.replace(READY_TASK, pull_request=PENDING),),
                            {"S3": "pr_open"},
                            WavePause(reason="client_login", resume_at=None),
                        ),
                    )
                ),
            ),
            (
                "checks not created yet on a task of a parked wave",
                create_reading(
                    waves=(
                        create_wave(
                            (without_checks,), {"S3": "verified"}, WavePause(reason="client_login", resume_at=None)
                        ),
                        create_wave((TaskFacts(name="S5", branch="feature/S5-task"),), {"S5": "parked"}),
                    )
                ),
            ),
            (
                "a merge of brigade off the forge",
                create_reading(waves=(create_wave((delivered,), {"S3": "verified"}),)),
            ),
            ("a head moved since its delivery", create_reading(waves=(create_wave((moved,), {"S3": "verified"}),))),
            ("checks not created yet", create_reading(waves=(create_wave((without_checks,), {"S3": "verified"}),))),
            (
                "a pending check on a milestone",
                create_reading(milestones=(dataclasses.replace(MILESTONE, pull_request=PENDING),)),
            ),
            (
                "a wave parked on the forge account",
                create_reading(
                    waves=(create_wave((READY_TASK,), {}, WavePause(reason="forge_account", resume_at=None)),)
                ),
            ),
            (
                "an unavailability of the forge account no answer followed",
                create_reading(waves=(dataclasses.replace(READY_WAVE, forge_account_unavailable=True),)),
            ),
            ("a due study", create_reading(studies=(WEEKLY_STUDY,))),
            ("a due order", create_reading(orders=(due_order,))),
            ("a task at work", create_reading(waves=(create_wave((READY_TASK,), {"S3": "fixing"}),))),
            ("a rebase due", create_reading(waves=(create_wave((behind,), {"S3": "verified"}),))),
            ("a failed check", create_reading(waves=(create_wave((failing,), {"S3": "verified"}),))),
            (
                "a failed check on a milestone",
                create_reading(milestones=(dataclasses.replace(MILESTONE, pull_request=FAILED),)),
            ),
            (
                "a milestone behind main",
                create_reading(milestones=(dataclasses.replace(MILESTONE, behind_main=True),)),
            ),
            ("a disturbed tick", dataclasses.replace(create_reading(), disturbed=True)),
        ]
        for name, reading in rows:
            with self.subTest(name):
                # Act
                rest = judge_rest(reading)

                # Assert
                self.assertEqual(rest, Rest(state="kept_awake"))

    def test_should_keep_the_tick_awake_on_a_head_that_begins_to_hold_an_act_or_whose_checks_are_pending(self):
        # Arrange
        queued = create_wave((TaskFacts(name="S3", branch="feature/S3-task"),), {})
        pending_hold = "main is pending at fedcba9, which holds @TASK.S3 of shop"
        blocked_hold = "main is blocked at fedcba9, required and never started: `lint`, which holds @TASK.S3 of shop"
        rows = [
            (RED_MAIN, frozenset(), HOLD_OF_S3),
            (PENDING_MAIN, frozenset({pending_hold}), pending_hold),
            (BLOCKED_MAIN, frozenset({blocked_hold}), blocked_hold),
        ]
        for held_by, previous_holds, hold in rows:
            with self.subTest(hold=hold):
                # Arrange
                reading = create_reading(
                    waves=(queued,), actions=(LAUNCH_S3,), held=(HeldAction(action=LAUNCH_S3, held_by=held_by),)
                )

                # Act
                rest = judge_rest(dataclasses.replace(reading, previous_holds=previous_holds))

                # Assert
                self.assertEqual(rest, Rest(state="kept_awake", holds=(hold,)))
