from brigade.ledger.branch_base_gone import BranchBaseGone
from brigade.ledger.branch_kept import BranchKept
from brigade.ledger.budget_applied import BudgetApplied
from brigade.ledger.constraint_delivered import ConstraintDelivered
from brigade.ledger.forge_account_unavailable import ForgeAccountUnavailable
from brigade.ledger.inbox_dismissed import InboxDismissed
from brigade.ledger.inbox_recorded import InboxRecorded
from brigade.ledger.milestone_branch_cut import MilestoneBranchCut
from brigade.ledger.milestone_closed import MilestoneClosed
from brigade.ledger.milestone_created import MilestoneCreated
from brigade.ledger.milestone_pr_described import MilestonePrDescribed
from brigade.ledger.milestone_pr_opened import MilestonePrOpened
from brigade.ledger.milestone_rebase_launched import MilestoneRebaseLaunched
from brigade.ledger.milestone_rebased import MilestoneRebased
from brigade.ledger.milestone_reported import MilestoneReported
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.order_done import OrderDone
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.pattern_ratified import PatternRatified
from brigade.ledger.plan_lint_failed import PlanLintFailed
from brigade.ledger.pr_merged import PrMerged
from brigade.ledger.repair_pr_opened import RepairPrOpened
from brigade.ledger.run_client_switched import RunClientSwitched
from brigade.ledger.run_finished import RunFinished
from brigade.ledger.run_noted import RunNoted
from brigade.ledger.run_profiled import RunProfiled
from brigade.ledger.signal_recorded import SignalRecorded
from brigade.ledger.step_done import StepDone
from brigade.ledger.step_failed import StepFailed
from brigade.ledger.task_branch_cut import TaskBranchCut
from brigade.ledger.task_parked import TaskParked
from brigade.ledger.task_pr_opened import TaskPrOpened
from brigade.ledger.task_preflighted import TaskPreflighted
from brigade.ledger.task_promoted import TaskPromoted
from brigade.ledger.task_rebased import TaskRebased
from brigade.ledger.task_reported import TaskReported
from brigade.ledger.task_review_answered import TaskReviewAnswered
from brigade.ledger.task_state import TaskState
from brigade.ledger.task_verdict import TaskVerdict
from brigade.ledger.tick_action_failed import TickActionFailed
from brigade.ledger.tick_action_passed import TickActionPassed
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.ledger.tick_action_unplanned import TickActionUnplanned
from brigade.ledger.tick_slept import TickSlept
from brigade.ledger.tick_watch_failed import TickWatchFailed
from brigade.ledger.tick_woken import TickWoken
from brigade.ledger.undeclared_event import UndeclaredEvent
from brigade.ledger.wave_blocked import WaveBlocked
from brigade.ledger.wave_cancelled import WaveCancelled
from brigade.ledger.wave_closed import WaveClosed
from brigade.ledger.wave_merged import WaveMerged
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_pr_opened import WavePrOpened
from brigade.ledger.wave_reported import WaveReported
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted

LEDGER_SCHEMA_VERSION = 1
RUN_FINISHED_SCHEMA_VERSION = 3
WAVE_STARTED_SCHEMA_VERSION = 2
TASK_PREFLIGHTED_SCHEMA_VERSION = 2
WRITTEN_SCHEMA_VERSIONS = {
    RunFinished.name: RUN_FINISHED_SCHEMA_VERSION,
    WaveStarted.name: WAVE_STARTED_SCHEMA_VERSION,
    TaskPreflighted.name: TASK_PREFLIGHTED_SCHEMA_VERSION,
}
DECLARED_EVENTS = {
    kind.name: kind
    for kind in (
        RunFinished,
        RunClientSwitched,
        WaveStarted,
        WaveParked,
        WaveBlocked,
        WaveResumed,
        WaveReported,
        WavePrOpened,
        WaveClosed,
        WaveCancelled,
        TaskParked,
        TaskState,
        PrMerged,
        OrderStarted,
        StepDone,
        StepFailed,
        OrderParked,
        OrderDone,
        SignalRecorded,
        PatternRatified,
        ConstraintDelivered,
        ForgeAccountUnavailable,
        PlanLintFailed,
        TaskPrOpened,
        MilestoneCreated,
        MilestoneBranchCut,
        MilestonePrOpened,
        RepairPrOpened,
        MilestonePrDescribed,
        MilestoneRebased,
        MilestoneRebaseLaunched,
        MilestoneClosed,
        MilestoneReported,
        WaveMerged,
        TaskPromoted,
        TaskPreflighted,
        TaskVerdict,
        TaskReviewAnswered,
        TaskRebased,
        TaskReported,
        TickActionFailed,
        TickActionPassed,
        TickActionRetryRequested,
        TickActionUnplanned,
        TickSlept,
        TickWatchFailed,
        TickWoken,
        InboxRecorded,
        InboxDismissed,
        NoticeDismissed,
        BudgetApplied,
        BranchKept,
        BranchBaseGone,
        TaskBranchCut,
        RunNoted,
        RunProfiled,
    )
}
LedgerEvent = (
    RunFinished
    | WaveStarted
    | WaveParked
    | WaveBlocked
    | WaveResumed
    | WaveReported
    | WavePrOpened
    | WaveClosed
    | WaveCancelled
    | TaskParked
    | TaskState
    | PrMerged
    | OrderStarted
    | StepDone
    | StepFailed
    | OrderParked
    | OrderDone
    | SignalRecorded
    | PatternRatified
    | ConstraintDelivered
    | ForgeAccountUnavailable
    | PlanLintFailed
    | TaskPrOpened
    | MilestoneCreated
    | MilestoneBranchCut
    | MilestonePrOpened
    | MilestonePrDescribed
    | MilestoneRebased
    | MilestoneRebaseLaunched
    | MilestoneClosed
    | MilestoneReported
    | WaveMerged
    | TaskPromoted
    | TaskPreflighted
    | TaskVerdict
    | TaskReviewAnswered
    | TaskRebased
    | TaskReported
    | TickActionFailed
    | TickActionPassed
    | TickActionRetryRequested
    | TickActionUnplanned
    | TickSlept
    | TickWatchFailed
    | TickWoken
    | InboxRecorded
    | InboxDismissed
    | NoticeDismissed
    | BudgetApplied
    | BranchKept
    | BranchBaseGone
    | TaskBranchCut
    | RunNoted
    | RunProfiled
    | UndeclaredEvent
)
