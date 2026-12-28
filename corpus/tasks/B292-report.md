# REPORT brigade_B292

- TASK: B292
- PROJECT: brigade
- TASK_ROW: B292 verified #503
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 2
- STATISTIC: files 32
- STATISTIC: insertions 919
- STATISTIC: deletions 216
- STATISTIC: rounds to pass B292 1
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +20 -6
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +84 -4
- NARRATIVE: B292 is verified at the first review of pull request 503, which is open into main and waits for the user's merge; the task was neither parked nor failed.
- NARRATIVE: Delivered, by its criteria: Home is answered without the dry run of the tick, from the causes the last full tick wrote, and says when they were read; the block Next tick runs the dry run on its button alone.
- NARRATIVE: Cost, from the ledger of brigade_w65: 2 runs, 92 turns, 37 min 25 s of run time, 7.99 USD, within 1 h 25 min from the start of the wave (13:15:20Z) to verified (14:40:20Z) on 2026-12-28.
- NARRATIVE: Build: 1 run, 1 segment, 63 turns of a budget of 75, 32 min 34 s, 6.03 USD; its first edit came at turn 31, and it opened the pull request at 14:12:54Z.
- NARRATIVE: Review: 1 run, 29 turns of a budget of 40, 4 min 51 s, 1.96 USD; verdict pass with no finding on head 83e69e67.
- NARRATIVE: Went well: no remediation was run; the preflight found nothing to correct, and the 12 checks of head 83e69e67 are successful in the pull request collection.
- NARRATIVE: Went well: each of the 14 criteria of B292 cites at least one test or passage that proves it, and 510 of the 919 lines inserted are under tests/.
- NARRATIVE: Went wrong: the wave, not the task, was parked on the forge account the second it started, and a tick resumed it by itself 25 min later (13:40:20Z); the ledger of the wave does not say what the account answered.
- NARRATIVE: Not established: the time Home now takes. The first criterion sets a bound of 2 s and asks the pull request to give the time measured; the collectors gathered no pull request body, and the test the criterion cites proves the absence of the dry run, not the time.
- NARRATIVE: To change next time: the collection of a task report carries the body of its pull request, so that a figure a criterion asks for there can be reported.
- SAMPLING: brigade/dashboard/data/dashboard.js (+60 -43): the largest change of code outside the tests; read when a poll is skipped and whether a request that fails lets the next poll of its region start.
- SAMPLING: brigade/commands/tick.py (+16 -6) and brigade/tick/run_cycles.py (+2): code every tick runs, for every project; read that a tick that stands down writes nothing.
- SAMPLING: brigade/tick/tasks_not_launched.py (+32) and read_tasks_not_launched.py (+18): both new; read that the file is replaced whole and that an unreadable one gives no reading instead of an error.
- SAMPLING: brigade/tick/list_held_tasks.py (+7) and plan_launches.py (+4): the causes written are to be those the dry run computes; read that both come from the same function.
- SAMPLING: brigade/dashboard/render_home.py (+57 -18): read the words given to a task the reading does not name, to a scan holding new signals and to a parked study.
- SAMPLING: brigade/commands/status.py (+34 -10): brigade status --json gains tasks_not_launched; read what it holds with no reading yet.
- SAMPLING: corpus/decisions.awawa (+20 -6): 6 lines of recorded decisions were removed or reworded, which no criterion of B292 asks for by name; read that they still say what was ruled.

## Tester steps

| # | test |
| --- | --- |
| 1 | brigade listed no manual test, the pull request not being merged; the steps below are drawn from the criteria of B292, and this report did not run them. |
| 2 | Speed: open Home and time the request GET /views/status in the network tab of the browser; it answers in under 2 s, where it took 23 to 27 s. |
| 3 | Causes: with a task queued in an open wave, let a full tick end and open Home; At work says why the task was not launched and when that was read, and brigade status --json holds the same causes and instant under tasks_not_launched. |
| 4 | Task launched since: once a tick has launched a task the reading named, Home shows no cause for it; a queued or parked task the reading does not name reads as not looked at yet, never as free to start. |
| 5 | No reading: move tasks-not-launched.json out of the state directory of brigade and reload Home; the page is whole and says the causes come with the next tick; let a full tick end, and the causes are back. |
| 6 | Loading: slow the network down in the browser and open Home; the main area shows a sign of loading until the content comes, and a screen reader announces it. |
| 7 | Polls: with the network still slowed down, watch the network tab for a minute; no second request of a region starts while its last one is pending. |
| 8 | Next tick: load Home and wait for a new tick; the block stays empty with a sentence saying what its button does; press the button, and it shows a sign of loading, then the plan and when it was read. |
| 9 | Scans: with a scan holding new signals, Home says it holds new signals, gives their count and a link to the Inbox, and does not call it parked. |
| 10 | Parked study: with a study whose last run parked, Needs you lists it with its reason, its age and the command that resumes it; run that command, and it resumes. |
| 11 | Access: reach and press the button of Next tick with the keyboard alone, and the focus stays on it; check a contrast of 4.5:1 or more on the added texts in both themes. |
| 12 | Narrow window: at 390 px wide, Next tick and the rows of Needs you with their commands scroll sideways nowhere and cut no text; the tests cited read the stylesheet, so look at the page itself. |
