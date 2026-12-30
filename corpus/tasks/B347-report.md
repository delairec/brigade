# REPORT brigade_B347

- TASK: B347
- PROJECT: brigade
- TASK_ROW: B346 pr_open #514
- TASK_ROW: B347 verified #515
- STATISTIC: tasks 2
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 7
- STATISTIC: files 531
- STATISTIC: insertions 4659
- STATISTIC: deletions 1904
- STATISTIC: rounds to pass B347 2
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +85 -0
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +155 -19
- NARRATIVE: B347 is verified and waits for the user's merge: pull request 515 into main passed its second review at head 9097065d on 2026-12-30T16:49:53Z, with no finding left and its 13 check runs green.
- NARRATIVE: What it delivers: on GitHub, only the checks the forge requires on a branch decide whether a head is green, merged, rebased or verified; an optional check that fails is told in the log of the tick and once in the Inbox; a required check that never started blocks its pull request and is told once in the Inbox.
- NARRATIVE: What it adds to the registry: PROJECT.COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED, true by default, read only where the main branch requires no check; every check run then counts, but the neutral and skipped ones, and each tick and brigade doctor warn of it.
- NARRATIVE: Perimeter of the statistics above: tasks 2 and runs 7 cover the whole wave brigade_w70, B346 included; the files, the insertions and the deletions are those of B347 alone.
- NARRATIVE: Cost, from the ledger events of B347 in wave brigade_w70: 4 runs in 5 segments, 258 turns, 107 minutes of run time, 2 h 11 min from the start of the wave to the passing verdict.
- NARRATIVE: Cost in dollars: 7.37 USD over the 4 segments that ended by themselves; the segment cut at the wall-time limit, 123 of the 258 turns, records no cost, so the total is not known.
- NARRATIVE: Build: 2 segments, 123 then 39 turns, 47.0 then 39.9 minutes; the first was cut at its wall-time limit of 2820 s, the second opened the pull request.
- NARRATIVE: First review, 36 turns, 4.4 minutes: changes asked on 2 findings, both high, both reproduced by the reviewer.
- NARRATIVE: First high finding: GitHub answers HTTP 403 to the rules of a branch on a private repository of a free plan; the reading failed there, so brigade no longer delivered a project it delivered before this change.
- NARRATIVE: Second high finding: a required check that is a commit status, posted by an external service, was dropped and so counted as missing; the pull request stayed blocked for good while GitHub showed it mergeable.
- NARRATIVE: Remediation: 1 segment, 40 turns, 14.0 minutes; both findings are answered as fixed by 9097065d, the first proven by unit tests and live on a private repository, the second by unit tests.
- NARRATIVE: Second review, 20 turns, 2.0 minutes: pass, with no finding.
- NARRATIVE: What went well: the first review found both defects before the merge, and one round of remediation closed them.
- NARRATIVE: What went wrong: the first segment of the build reached the wall-time limit after 123 turns for a budget of 75, its first edit at turn 31. The ledger does not say what those turns were spent on.
- NARRATIVE: What went wrong: both defects are answers of GitHub the build did not cover, the plan of the repository for one, the commit statuses for the other.
- NARRATIVE: To change next: have a task that reads a new answer of the forge name, among its SPEC lines, the kinds of repository and of check it is proven on: private on a free plan, commit status, account without the right to read.
- NARRATIVE: To change next: split a task of this size before it is ratified; B347 holds 29 SPEC lines, and its diff changes 52 files under brigade/ (1,109 insertions) and 55 under tests/ outside the recordings (2,632 insertions).
- NARRATIVE: Of the 531 files, 415 are recordings of awawa under tests/awawa/recordings (587 insertions, 1,659 deletions); the 116 others are what there is to read.
- NARRATIVE: B346, the other task of the wave, is not verified: pull request 514 is open, its 4 findings answered as fixed by 3e98782c and its second review not yet run in the evidence collected.
- NARRATIVE: The package lists no manual test, the task not being merged: the tester steps below are drawn from the SPEC lines of B347 and from the wiki pages of its branch, and none of them was carried out by hand in the evidence collected.
- SAMPLING: corpus/decisions.awawa (+85 -0): the remediation recorded there a decision of its own, `@DECISION.ACommitStatusIsReadAsACheckRunAndAPlanWithoutRulesAsABranchTheRulesRequireNoCheckOn`; the evidence shows no ruling of the user on it, so read it as a rule to accept or refuse.
- SAMPLING: brigade/adapters/forges/github.py (+136 -27), the place of both high findings: check how the 403 of a free plan is told from any other 403, which still fails the reading; the answer to the finding quotes GitHub's sentence, so a change of that sentence is worth a thought.
- SAMPLING: brigade/forge_checks/read_check_rules.py (+29) with brigade/forge_checks/is_check_run_counted.py (+9) and brigade/forge_checks/sort_check_runs.py (+24): the rule that says which check counts; everything else rests on these 62 lines.
- SAMPLING: brigade/tick/judge_head.py (+21 -4) and brigade/forge_checks/count_pull_request_checks.py (+38): check that a head a required check did not run on is pending or blocked, never green.
- SAMPLING: brigade/tick/decide.py (+42 -8) and brigade/tick/are_checks_passed.py (+2 -3): the merge gate and the check repair; check that an optional check holds no merge and launches no repair.
- SAMPLING: brigade/commands/tick.py (+67 -28), the second largest change of the code, with tests/unit/commands/test_tick.py (+152 -5): what a project becomes in a tick when its required checks cannot be read.
- SAMPLING: brigade/inbox/follow_optional_checks.py (+54) and brigade/inbox/follow_missing_checks.py (+36): one signal per project and check, closed when the check succeeds or is no longer missing.
- SAMPLING: wiki/Projects.md (+28), section « The check runs that count »: the wording a user reads to choose the new setting; its default, true, applies to every project whose main branch requires no check.
- SAMPLING: tests/awawa/recordings: open two or three of the 415 files at most; most of those listed are renames with one line changed.

## Tester steps

| # | test |
| --- | --- |
| 1 | Preparation: run brigade from the branch of pull request 515, or from main once it is merged, on a registered GitHub project where you can choose the required checks of the main branch and make a check fail at will. |
| 2 | Optional failure holds nothing: on an open pull request whose required checks all pass, make a check that is not required fail, then run brigade tick --once. The head is still read as green, its merge and its rebase go ahead, and no check repair is launched. |
| 3 | Optional failure is told: in the log of that same tick, one line names the project, the check and the pull request, in the form « the optional check <name> concluded failure on pull request <n> ». |
| 4 | One signal: run brigade inbox list --json. One signal of kind optional_check names the project and the check. Make the same check fail on another commit or another pull request and run the tick again: there is still one signal. |
| 5 | End of the signal: make that check succeed again and run brigade tick --once. The signal leaves the Inbox. |
| 6 | Neutral or skipped: have a required check conclude neutral or skipped, the others passing. The head is green; a required check that is cancelled still turns it red. |
| 7 | Required check that never starts: require on the forge a check no workflow runs, open a pull request, let its other jobs end and wait more than one minute, then run brigade tick --once. The pull request is blocked, neither merged nor rebased, and one signal of kind missing_check names the check and says to correct the setting on the forge or in the workflow. |
| 8 | End of the block: remove that check from the required ones and run brigade tick --once. The pull request is no longer blocked and the signal leaves the Inbox. |
| 9 | Main branch that requires nothing: on a project with no required check and no COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED, run brigade doctor, then brigade tick --once. Each prints one warning with the project, the fact that every check run counts and the two ways out; a failed check turns the head red. |
| 10 | The setting on false: write COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false on that project and start again. The warning is gone, and a failed check run no longer turns the head red: the checks brigade runs locally decide. |
| 11 | Private repository of a free plan, the case of the first high finding: run brigade tick --once on such a project. The tick serves its wave as before and reports no HTTP 403. |
| 12 | Commit status, the case of the second high finding: require a check that an external service posts as a commit status, let it succeed, then run brigade tick --once. The pull request is not blocked and no missing_check signal appears. |
