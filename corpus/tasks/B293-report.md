# REPORT brigade_B293

- TASK: B293
- PROJECT: brigade
- TASK_ROW: B293 verified #508
- TASK_ROW: B297 running #505
- STATISTIC: tasks 2
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 5
- STATISTIC: files 156
- STATISTIC: insertions 4581
- STATISTIC: deletions 199
- STATISTIC: rounds to pass B293 2
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +29 -0
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +207 -6
- NARRATIVE: B293 is verified and waits for the user's merge: #508 into main passed its second review at head 0b32f2ce, with no finding, and its 12 checks are green (pull request list collected 2026-12-28 with this study).
- NARRATIVE: Delivered, as the criteria of the task state it: the tick sleeps after 3 ticks with nothing left, or after 12 awaiting the user alone; a light watch then runs every five minutes, and one full tick a day.
- NARRATIVE: The first review, at head 4cf56ffd, asked for changes with 2 findings, 1 high and 1 low; both were answered as fixed by commit 0b32f2ce.
- NARRATIVE: The high finding: a pull request ready for the merge with a check concluded neutral kept the tick awake for ever, 20 ticks out of 20 on the snapshot of planet_crafter_save_tools #324, so the sleep awaiting the user was not reached there.
- NARRATIVE: The low finding: apply_actions kept any value an executor returned as a held head, so judge_rest could raise AttributeError on a tick stopped at its cap of 10 cycles.
- NARRATIVE: The runs of B293 cost 21.32 USD over 252 turns and 94.8 minutes of run time: 5 segments in 4 runs, from the run.finished events of brigade_w67.
- NARRATIVE: The build is 72 % of that cost, 15.29 USD in 2 segments of run 20261228T174626Z-ab18df: the first stopped on its soft limit at 121 turns for a budget of 75, 47.0 minutes and 13.66 USD; the second ended done in 41 turns, 24.7 minutes and 1.63 USD.
- NARRATIVE: The first review took 45 turns for a budget of 40, 7.4 minutes and 3.19 USD; the remediation 27 turns, 13.8 minutes and 1.69 USD; the second review 18 turns, 1.9 minutes and 1.15 USD.
- NARRATIVE: The 156 files, 4581 insertions and 199 deletions are those of the B293 branch alone: 97 files in brigade/, 52 in tests/, 5 in wiki/, 2 in corpus/; 40 of the files of brigade/commands/ change by the same +2 -1.
- NARRATIVE: The statistic runs 5 above counts the wave: 4 runs of B293 and 1 of B297.
- NARRATIVE: B297, the other task of the wave, is outside this report: its rebase run was cut at the wall-time limit of 1140 s after 8 turns, and the ledger holds its park at 18:17:06Z, which the row running and the statistic parked 0 above do not show.
- NARRATIVE: For the next wave: a task of 37 SPEC lines did not fit one build segment of 75 turns; a task of this size is worth splitting when it is refined.
- SAMPLING: brigade/tick/judge_rest.py, 201 lines, the largest new module: it decides whether the tick may sleep and held the high finding; compare the cases that keep the tick awake with the criteria and with tests/unit/tick/test_judge_rest.py, 349 lines.
- SAMPLING: brigade/tick/are_checks_passed.py, 13 lines: the remediation left it unchanged and counting success alone, for the merges and rebases of the pull requests of tasks; check whether the pull request of a task naming no milestone, with a neutral check, still keeps the tick awake. The evidence collected does not settle it.
- SAMPLING: brigade/system/is_conclusion_failing.py, 5 lines, and brigade/collectors/check_runs.py, +2 -2: the correction gives the collector and judge_rest one shared reading of a failed check; confirm that the collector judges as before.
- SAMPLING: brigade/tick/decide.py, +12 -60: the largest removal of the branch, in the module that plans the actions; check that what left it stands unchanged in the new modules of brigade/tick/.
- SAMPLING: brigade/tick/watch_for_work.py, 59 lines, and brigade/tick/list_due_instants.py, 34 lines: work the watch misses waits for the daily tick; read what happens when the reading of one project fails.
- SAMPLING: tests/unit/test_command_wakes.py, 112 lines, with two or three of the 40 command files changed by +2 -1: read the list of commands that wake the tick, a wrong entry there leaving brigade asleep after a request or waking it on a read.
- SAMPLING: corpus/decisions.awawa, +29 -0: check that the amendment on the stale tick of brigade scheduler status says what the criteria say for a sleeping tick.

## Tester steps

| # | test |
| --- | --- |
| 1 | brigade lists no manual test, #508 not being merged; the steps below are drawn from the criteria of B293 and were not carried out by this report. Run them on the branch of #508, with a configuration and a state made for the test, so that the real timer is not involved. |
| 2 | Falling asleep: with no open wave, no live run and no open milestone pull request, run brigade tick --once three times, then brigade status. After the second tick it is still awake; after the third, brigade status says that the tick is asleep, since when, what it awaits and the command that wakes it. |
| 3 | Scheduler status: while it sleeps, run brigade scheduler status. It says the same sleep and exits 0, not stale. |
| 4 | Light watch: while it sleeps, run brigade tick --once again with nothing changed. No full tick runs and the tick stays asleep. |
| 5 | Read-only commands: while it sleeps, run brigade status and brigade tick --dry-run, and open the dashboard. The tick is still asleep afterwards. |
| 6 | Waking by hand: run brigade scheduler wake, then brigade tick --once. A full tick runs. Run brigade scheduler wake again while the tick is awake: it changes nothing and says so. |
| 7 | Waking by a change: put the tick back to sleep, then push a commit to the main branch of a registered project, or edit config.toml. Within the next two firings a full tick runs, and the ledger records the wake with its cause, the ref or config.toml. |
| 8 | Awaiting the user alone: leave one verified pull request ready for the merge, its checks passed and no rebase due, and run twelve ticks. The tick sleeps at the twelfth, not at the eleventh, and brigade status names the pull request by its project and its number. Repeat with a milestone pull request that has one neutral check, the case of the first review. |
| 9 | Dashboard asleep: open Home. The heartbeat says in words that the tick is asleep and since when, Home says that brigade sleeps and not that it is stopped, and the button « Look for work now » stands in the heartbeat region alone. |
| 10 | Button: reach it with the Tab key, its focus visible, and press it with the keyboard. The page says that brigade is awake and looks for work at the next firing, five minutes at the latest, and the button is gone. |
| 11 | Reading comfort: with the tick asleep, look at the heartbeat and Home in both themes and in a window 390 px wide. No text is cut, and a screen reader announces what the press did. |
