# REPORT brigade_B307

- TASK: B307
- PROJECT: brigade
- TASK_ROW: B307 verified #510
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 4
- STATISTIC: files 96
- STATISTIC: insertions 3063
- STATISTIC: deletions 160
- STATISTIC: rounds to pass B307 2
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +35 -0
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +202 -6
- NARRATIVE: B307 is verified and waits for the user's merge: pull request 510 into main passed its second review at head e58416ec on 2026-12-29T21:02:33Z, with no finding left and its 12 check runs green.
- NARRATIVE: What it delivers: a tick action that failed three times in a row with the same error is on hold; brigade applies it again once an hour or on request (brigade inbox retry, or the button Retry now), tells the user once in the Inbox, and closes the signal when the action passes, fails with another error or is planned no more.
- NARRATIVE: Cost, from the ledger events of B307 in wave brigade_w69: 4 runs in 6 segments, 267 turns, 113 minutes of run time, 2 h 34 min from the start of the wave to the passing verdict.
- NARRATIVE: Cost in dollars: 5.91 USD over the 4 segments that ended by themselves; the 2 segments cut at the wall-time limit, 167 of the 267 turns, record no cost, so the total is not known.
- NARRATIVE: Build: 2 segments, 88 then 16 turns, 47.0 then 13.2 minutes; the first was cut at its wall-time limit of 2820 s, the second opened the pull request.
- NARRATIVE: First review, 40 turns, 4.7 minutes: changes asked on 2 findings, one high and one medium, each reproduced by the reviewer.
- NARRATIVE: High finding: a hold ended when the forge failed to read a pull request of the project, so the count started again, the action was retried every five minutes and the user was told a second time.
- NARRATIVE: Medium finding: a study or an order on hold still took one of the study_runs, so the next one due was not launched and the tick stayed awake.
- NARRATIVE: Remediation: 2 segments, 79 then 16 turns, 31.5 then 13.2 minutes, the first cut at its wall-time limit of 1890 s; both findings are answered as fixed by e58416ec.
- NARRATIVE: Second review, 28 turns, 3.2 minutes: pass, with no finding.
- NARRATIVE: What went well: both defects were found by the first review, before the merge, and one round of remediation closed them.
- NARRATIVE: What went wrong: the first segment of the build and of the remediation both reached the wall-time limit, after 88 turns for a budget of 75 and 79 turns for a budget of 50; the remediation made its first edit at turn 57. The ledger does not say what those turns were spent on.
- NARRATIVE: To change next: split a task of this size before it is ratified; B307 holds 38 SPEC lines and its diff touches 96 files in 17 packages, of which 48 files under brigade/ (812 insertions) and 40 under tests/ (1,941 insertions).
- NARRATIVE: The package lists no manual test, the task not being merged: the tester steps below are drawn from the SPEC lines of B307, and none of them was carried out by hand in the evidence collected.
- SAMPLING: brigade/tick/list_unplanned_actions.py (+21) with brigade/tick/build_snapshot.py (+33 -14): the place of the high finding; check that every read the tick can skip marks its project as read in part, since one that is missed ends a hold by mistake.
- SAMPLING: brigade/tick/decide.py (+3 -1), brigade/tick/hold_launches.py (+38) and brigade/orders/is_order_due.py (+1): the place of the medium finding; check that a study or an order on hold takes none of the study_runs and stays planned.
- SAMPLING: brigade/ledger/is_same_error.py (+12): any word holding a digit stands for any other, so two errors that differ only by an HTTP status, 404 or 502, count as the same; the SPEC asks for it, and it is worth confirming that it is what you want.
- SAMPLING: brigade/commands/tick.py (+82 -21), the largest change of the code, with tests/unit/commands/test_tick.py (+301 -3): the order in which a tick holds, applies, records and drops an action.
- SAMPLING: brigade/tick/judge_rest.py (+35 -5) and brigade/tick/list_due_instants.py (+11 -3): the sleep B293 delivered just before; check that an action on hold lets the tick sleep and that its retry wakes it.
- SAMPLING: brigade/tick/plan_launches.py (+5 -36) with brigade/tick/decide_launch.py (+36): code that seems moved from one file to the other, from the line counts alone; check that the rules of a launch are unchanged.
- SAMPLING: corpus/decisions.awawa (+35 -0): the task announces an amendment of the decision on the sleep of the tick; read it as a rule you will live with, its text not being in the evidence collected.

## Tester steps

| # | test |
| --- | --- |
| 1 | Preparation: run brigade from the branch of pull request 510, or from main once it is merged, on a project where you can make one tick action fail and then remove the cause. The evidence does not say how to provoke the failure; tests/cli/test_tick_of_an_action_on_hold.py does it for the automated test. |
| 2 | Hold: with the cause in place, run brigade tick --once three times, then a fourth within the hour. The first three each report the failed action; the fourth does not apply it and counts it neither as applied nor as failed. |
| 3 | Dry run: during the hold, run brigade tick --dry-run. It names the action on hold, its number of failures, its error and the instant of its next retry. |
| 4 | One signal: during the hold, run brigade inbox list --json. One signal tells this hold, with the action, what it acts on, the error, the number of failures, the first failure, the next retry and the command that retries it. After a retry that fails with the same error there is still one signal. |
| 5 | Retry by command: run brigade inbox retry <id> with the id of the signal, then brigade tick --once. The action is applied once, within the hour. Asked a second time before that tick, the command changes nothing and says so. |
| 6 | Refusals: run brigade inbox retry with an id that does not exist, then with the id of a signal of another kind. Each is refused with its reason. |
| 7 | Hourly retry: leave the action on hold for an hour after its last failure without asking for anything. The next tick applies it once; if it fails with the same error, the next retry moves one hour after that failure. |
| 8 | Dashboard: open the Inbox view during a hold. The signal says in words what failed, on what, how many times and since when, with the error and the next retry. Press Retry now: the button goes away and the signal says the retry comes at the next tick, five minutes at the latest. |
| 9 | Accessibility, to judge by eye and ear: reach and press Retry now with the keyboard alone and check that the focus is visible; listen to the result in a screen reader; look at the signal in both themes and in a window 390 px wide, where no text is cut. |
| 10 | End of the hold: remove the cause, ask for the retry and run brigade tick --once. The action passes, the signal leaves the Inbox and brigade tick --dry-run names the hold no more. |
| 11 | Sleep: leave an action on hold with nothing else to do until the tick sleeps. brigade status and brigade scheduler status name the action among what the tick awaits, with its next retry, and the tick wakes once that instant has come. |
| 12 | Forge failure, the case of the high finding: during a hold, make the forge fail to answer for one pull request of the project and run brigade tick --once. brigade tick --dry-run still names the hold with the same count, and no second signal appears. |
