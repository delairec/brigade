# REPORT brigade_B289

- TASK: B289
- PROJECT: brigade
- TASK_ROW: B289 verified #490
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 6
- STATISTIC: files 86
- STATISTIC: insertions 1549
- STATISTIC: deletions 284
- STATISTIC: rounds to pass B289 3
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/_schema.awawa +2 -6
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +37 -8
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +103 -19
- NARRATIVE: B289 is verified and waits for the user to merge pull request #490 into main: the third review passed commit 10384961 with no finding on 2026-12-26 at 20:58 UTC, and the 12 checks of the pull request are green.
- NARRATIVE: Delivered: a recipe holding a step of kind order, corpus or op is refused by brigade recipe lint, and brigade order new, brigade order run, brigade order resume and the tick start no run on a recipe the lint refuses.
- NARRATIVE: Delivered: the tick parks a due order whose recipe is refused, once and with one signal in the inbox, then launches it by itself at the first tick that finds the recipe corrected.
- NARRATIVE: Cost, summed over the 6 runs of the ledger: 16.56 USD, 214 turns, 88 minutes of run time; the build took 6.37 USD, the 3 reviews 5.02 USD, the 2 remediations 5.18 USD.
- NARRATIVE: Build, run 20261226T183547Z-cc3e57: 63 turns of a budget of 75, 40 minutes, first edit at turn 27; it opened #490.
- NARRATIVE: Review 1, 31 turns, asked for changes on one high and one medium finding: the order commands ran only the schema check of the lint, so a recipe with an undeclared placeholder still crashed brigade order new and left an order started with no end; and one unreadable recipe file ended the whole tick, for every project.
- NARRATIVE: Remediation 1, 44 turns of a budget of 50, fixed both in commit 50f79358: the order commands and the tick run the whole lint, and an unreadable recipe file fails the launch of its own order alone.
- NARRATIVE: Review 2, 28 turns, confirmed both fixes and found one medium defect the first remediation had brought in: a PREFLIGHT entity without its TITLE made the lint exit 70 and ended the whole tick, where the commit before launched the other orders.
- NARRATIVE: Remediation 2, 29 turns, fixed it in commit 10384961, each of its two tests seen failing first; review 3, 19 turns, passed.
- NARRATIVE: Went well: all 6 runs ended done in one segment each, within their budgets, and the reviews caught 3 defects before the merge, 2 of which ended the tick of every project.
- NARRATIVE: Went wrong: the title of the task asks that no recipe the lint refuses starts a run, while its acceptance lines ask only for the schema check of the lint; the build stopped at the schema check, and the high finding of review 1 is that gap.
- NARRATIVE: To change next: when a task is refined, hold each acceptance line against the title; and when a change makes the tick read a new kind of file or entity, ask for a test of that file unreadable or incomplete, the cause of both medium findings.
- REASON: B289 was neither parked nor failed; its wave, brigade_w62, was parked on forge_account from 17:50 to 18:34 UTC, 44 minutes before the first run. The ledger collected gives that word and no further cause.
- SAMPLING: brigade/tick/build_snapshot.py (+40 -16) and brigade/commands/tick.py (+34 -4): the tick now reads the recipe of each due order, and an error not caught there stops the tick of every project; reviews 1 and 2 each found one.
- SAMPLING: brigade/commands/_equip_recipe_resolvers.py (+37, new) with brigade/preflights/read_preflight_entity.py (+8 -3): the lint now looks up the preflight of a gate in the project and on the machine too, the change that brought in the finding of review 2.
- SAMPLING: brigade/commands/order_run.py (+17 -42): a run handed by --run-id is not checked again, its launcher having checked it; read that every launcher does.
- SAMPLING: brigade/orders/is_order_due.py (+9 -1) and brigade/tick/decide.py (+10 -5): the line between an order parked on its recipe, relaunched by itself, and an order parked at a step, relaunched by no tick.
- SAMPLING: corpus/decisions.awawa (+37 -8): the decision on an order parked on its recipe, which records that the check is the whole lint, while acceptance line 3 of B289, which line 4 refers to, still describes the schema check.
- SAMPLING: requirements-ci.txt (+5 -5): no acceptance line of B289 nor answer to a review mentions this file, and the evidence collected does not say why it changed.

## Tester steps

| # | test |
| --- | --- |
| 1 | The CLI lists no manual test, as #490 is not merged; the steps below are drawn from the acceptance lines of B289 and the answers to its reviews, and were not carried out by this report. Run them on the branch of #490, in a project made for the test. |
| 2 | Refused by the lint: write a recipe with a step of kind op and run brigade recipe lint on it. Expect exit code 1 and a message naming the step, the kind op and the five kinds accepted: collect, command, gate, judge, output. Do the same with the kinds order and corpus. |
| 3 | Refused at the order: run brigade order new on that recipe. Expect exit code 1 with the same message, no new order in the corpus of the project and no order.started in the ledger. |
| 4 | Refused beyond the kind of step: in a recipe otherwise correct, write {foo} in a command step without declaring foo as a param, then run brigade order new. Expect exit code 1 and a message saying that {foo} names no param of the recipe, not a KeyError. |
| 5 | Parked by the tick: make an order due on a refused recipe and let two ticks pass. Expect no run, one signal in the inbox and not two, and the message of the lint as the reason in brigade status and brigade order show. |
| 6 | Relaunched by the tick: correct that recipe, type no other command and let one tick pass. Expect the order launched and its signal gone from the inbox. |
| 7 | Resume refused: on an order parked at a step, whose run started with a recipe the lint now refuses, run brigade order resume. Expect exit code 1, the order still parked, and a message naming brigade order cancel and brigade order new as the way out. |
| 8 | One bad recipe harms no other order: save a recipe file in an encoding other than UTF-8, make an order due on it and another order due in a second project, then let one tick pass. Expect the first launch recorded as failed and the second order launched. |
| 9 | Pages: read the table of step kinds in wiki/Recipes.md and in the section Recipes of artifact/blueprint/parts/plan.html. Expect five kinds in each, and no row order, corpus or op. The published Blueprint page changes only when a session republishes it. |
