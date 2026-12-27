# REPORT brigade_B318

- TASK: B318
- PROJECT: brigade
- TASK_ROW: B318 verified #496
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 3
- STATISTIC: files 4
- STATISTIC: insertions 219
- STATISTIC: deletions 28
- STATISTIC: rounds to pass B318 1
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +17 -2
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +25 -1
- NARRATIVE: B318 is verified and its pull request 496 into main is open, waiting for the user to merge it: the only review passed with no finding, on head 00993da6 (ledger, 2026-12-27T15:33:14Z).
- NARRATIVE: What it changes: the context given to the planner now holds every decision in force of a project whose decisions write no STATUS. Before, it left them all out with no error and no warning: 184 decisions of a second project, as the task records it at ee39d47c.
- NARRATIVE: A decision without STATUS takes the default its project's schema declares, and is in force where the schema declares none. A decision without TITLE is shown by its entity name instead of stopping the command.
- NARRATIVE: Cost of the three runs, from the ledger: 125 turns, 60 min 14 s of run time, 5.74 USD. First build: 38 turns, 24 min 26 s, 2.59 USD. Second build: 60 turns, 33 min 18 s, 1.99 USD. Review: 27 turns, 2 min 31 s, 1.16 USD.
- NARRATIVE: What went well: each run ended done in one segment and under its budget of turns (75 for a build, 40 for the review), and the 12 checks of the pull request are green in the pull request list collected at 15:35:52Z.
- NARRATIVE: What went wrong, first: the wave brigade_w63 was parked as it started, at 14:05:01Z, for the reason forge_account, and resumed at 14:12:15Z, 7 min 14 s later. The task had not started; the ledger does not say what made the account unavailable.
- NARRATIVE: What went wrong, second: the task was built twice. At 14:40:08Z, once the pull request was open, the tick sent it back to fixing because the entity of the task had been amended on main; the branch did not descend from main at 9f68655b either. That second build is 35% of the cost, 1.99 of 5.74 USD.
- NARRATIVE: What the next task should change: amend the entity of a task on main before its build starts or after its merge, not while it runs.
- NARRATIVE: Not in the evidence collected: what the amendment changed in the task, what the second build changed in the code, and the text of the diff, of which only the line counts per file were collected.
- SAMPLING: brigade/planning/assemble_plan_context.py (+35 -10), the only production file changed: read _read_status_left_out, which decides what a missing STATUS means, a wrong answer there hiding a ruling from the planner or showing it a dead one.
- SAMPLING: brigade/planning/assemble_plan_context.py, _find_title and _read_task_title: a decision without TITLE is tolerated, an open task without TITLE is still refused; check that the two cases stay apart.
- SAMPLING: corpus/decisions.awawa (+17 -2): read whether the wording matches the user's ruling of 2026-12-27, a decision without TITLE shown by its entity name; decisions bind the tasks that follow.
- SAMPLING: tests/unit/planning/test_assemble_plan_context.py (+142 -15): read the 15 deleted lines first, to see that no case on decisions that write STATUS was weakened.

## Tester steps

| # | test |
| --- | --- |
| 1 | Nothing is merged yet, so brigade lists no manual test; these steps are drawn from the criteria of the task and run on the branch of pull request 496. No collected evidence shows them done by hand. |
| 2 | Decisions without STATUS: take a project whose schema gives STATUS the default active, with some decisions that write no STATUS and at least one archived. Run brigade plan context on it. Every decision without STATUS is listed, the archived one is not. |
| 3 | Another default: in a scratch copy of that project, declare on DECISION a default other than active, keeping active on the schema of every type. Run the command again. The decisions without STATUS are no longer listed: the default of DECISION prevails. |
| 4 | No default: in the scratch copy, remove the default of STATUS from both schemas. Run the command again. The decisions without STATUS are listed. |
| 5 | Decision without TITLE: with a decision in force that has no TITLE, run the command. It succeeds and shows that decision by its entity name. |
| 6 | Task without TITLE: in the scratch copy, remove the TITLE of a draft or todo task. Run the command. It stops with exit code 1 and its message names that task. |
| 7 | No regression: on a project whose decisions all write STATUS, run the command on main then on the branch. The two outputs are the same. |
