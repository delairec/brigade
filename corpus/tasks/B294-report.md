# REPORT brigade_B294

- TASK: B294
- PROJECT: brigade
- TASK_ROW: B294 verified #519
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 2
- STATISTIC: files 749
- STATISTIC: insertions 10489
- STATISTIC: deletions 8800
- STATISTIC: rounds to pass B294 1
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +37 -2
- NARRATIVE: B294 is delivered and verified in one review round: pull request #519 is open into main, ready, with 13 of 13 checks green, and waits for the user's merge.
- NARRATIVE: What changes: a project whose POLICY names no PLAN_REVIEW now leaves the plan of a request to the user, where brigade merged it itself before. PLAN_REVIEW auto, once written, keeps the former behaviour.
- NARRATIVE: On a project of FORGE none, brigade leaves the plan on the branch plan/<request> and names the command that merges it, git -C <PATH> merge plan/<request>, in plan record, request show and the tick. It never runs that command, and builds nothing of the plan before the merge.
- NARRATIVE: The plan counts as merged once the main branch holds the milestone of the request, so a squash, a rebase or a cherry-pick ends the naming as a plain merge does.
- NARRATIVE: The task took 1 h 25 min, from the start of wave brigade_w72 on 2026-12-31 at 22:45Z to the verified state on 2027-01-01 at 00:10Z (ledger).
- NARRATIVE: Build, run 20261231T224500Z-5a7f47, took two segments. The first was cut at its wall-time limit of 2820 s after 57 turns, its first edit coming at turn 32. The second finished in 26 turns and 773 s, and opened the pull request.
- NARRATIVE: Review, run 20270101T000550Z-835324, took 26 turns and 161 s. Its verdict is pass, with one finding of grade low.
- NARRATIVE: The finding, left open: brigade request show exits 1 and prints nothing for a planned request of a project of FORGE none whose clone is missing at PATH, where the tick skips the same project and says so on stderr (brigade/commands/request_show.py:44). The review asks for no change before the merge.
- NARRATIVE: Recorded cost: 0.88 USD for the second build segment and 1.56 USD for the review. The ledger holds no cost for the first build segment, the longest of the three, so the total is unknown.
- NARRATIVE: Of the 749 files changed, 713 are recordings under tests/awawa/recordings (+9518 -8729). The other 36 carry the change: 15 under brigade/ (+200 -27), 18 under tests/ (+701 -31), 2 wiki pages (+33 -11) and the corpus (+37 -2). The collected evidence does not say why the recordings were rewritten.
- NARRATIVE: For the next wave: the first build segment spent 31 turns before its first edit, then met its time limit. A longer limit or a smaller task may avoid the second segment.
- SAMPLING: brigade/planning/record_plan.py (+39 -22): the largest change to existing code. Read what a replay does when the plan branch exists, under ask and under auto, with the main branch holding the plan or not.
- SAMPLING: brigade/waves/read_plan_review.py (+6 -3): the new default. Check that only a written auto lets brigade merge, whatever default an installed schema still declares.
- SAMPLING: brigade/waves/is_plan_merged.py (+21 -0): the rule that ends the naming of the command, a plan merged once the main branch holds its milestone, with no reading of ancestry.
- SAMPLING: brigade/commands/request_show.py (+21 -0) beside brigade/tick/read_plans_to_merge.py (+45 -0): both name the same command, and the open finding is a case where request show and the tick differ, the missing clone.
- SAMPLING: tests/cli/test_plan_left_to_the_user_without_a_forge.py (+42 -0): the whole path without a forge, by the command named and by a squash.
- SAMPLING: Two or three of the 713 files under tests/awawa/recordings: enough to see whether they changed for one common reason, which the collected evidence does not state.

## Tester steps

| # | test |
| --- | --- |
| 1 | Before you start: #519 is not merged, so test from its branch, fix/B294-a-project-naming-no-plan-review-has-the, on a sandbox project and never on a real one. No manual test was listed for this task; the steps below are drawn from its specification. |
| 2 | Default on GitHub: on a sandbox GitHub project whose POLICY has no PLAN_REVIEW line, have a request planned. Expected: the pull request of the plan is open and stays open until you merge it. |
| 3 | Default without a forge: on a sandbox project of FORGE none with no PLAN_REVIEW line, have a request planned. Expected: the main branch has not moved, the branch plan/<request> exists, and brigade plan record printed a line starting with to merge: followed by the git command. |
| 4 | Finding the command again: on the project without a forge, before merging, run brigade request show <request>. Expected: the same to merge: line. With --json, the command is under merge_command. |
| 5 | The tick waits: on the same project, still before merging, run brigade tick --once. Expected: it prints the to merge: line, starts no wave for the plan and cuts no branch for its milestone. |
| 6 | Plain merge: run the command brigade named, then brigade tick --once. Expected: the to merge: line is gone, from brigade request show too, and the branch of the milestone is cut. |
| 7 | Squash merge: on a fresh request of the project without a forge, run git merge --squash plan/<request> in the clone and commit, then brigade tick --once. Expected: the same result as with the plain merge. |
| 8 | Automatic mode: write PLAN_REVIEW auto in the POLICY of the sandbox and have a new request planned. Expected: brigade merges the plan itself, by its pull request on GitHub, or by moving the main branch to the plan commit without a forge, and prints no to merge: line. |
| 9 | Abandoned plan: without a forge and under the default, delete the branch plan/<request> before merging it, then run brigade request show <request>. Expected: no to merge: line, and the request still planned until you cancel it. |
| 10 | Known defect, to confirm: move the clone of the sandbox without a forge away while a request is planned, then run brigade request show <request>. The review found that it exits 1 and prints nothing, while brigade tick --once skips the project with a message. |
