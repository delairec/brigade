# REPORT brigade_B343

- TASK: B343
- PROJECT: brigade
- TASK_ROW: B297 running
- TASK_ROW: B343 verified #504
- STATISTIC: tasks 2
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 4
- STATISTIC: files 30
- STATISTIC: insertions 1575
- STATISTIC: deletions 152
- STATISTIC: rounds to pass B343 1
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +20 -0
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +44 -1
- NARRATIVE: B343 is delivered and verified: pull request 504 into main is open and waits for the user's merge; the verdict at head 83f47f02 is pass with 0 findings, at the first verification.
- NARRATIVE: The tick now recognises a commit rewritten by a rebase by its patch-id, so it removes a merged local branch it used to keep for ever; it corrects pull requests 362 and 410.
- NARRATIVE: The tick now also removes a local branch heading no pull request, once the main branch contains it, no worktree holds it and it has not moved for seven days; one whose last move git can no longer date is kept and signalled once in the inbox.
- NARRATIVE: The three runs of B343 in the ledger, build, rebase and review, cost 7.50 USD, 91 turns and 38 min of run time; the task went from running at 14:55:20Z to verified at 15:55:00Z on 2026-12-28.
- NARRATIVE: Build (ada): done in 45 turns of 75, 21 min 51 s, 5.08 USD; its first edit came at turn 23.
- NARRATIVE: Rebase (rebaser): done in 15 turns of 30, 12 min 47 s, 0.31 USD; the preflight of 15:20:18Z had failed on ancestry alone, head f4521dd9 not descending from main at 7c72dc85.
- NARRATIVE: Review (prudence): done in 31 turns of 40, 3 min 29 s, 2.11 USD; the preflight of 15:50:04Z before it had no failing check.
- NARRATIVE: The 12 checks of pull request 504 on the forge succeeded, as collected on 2026-12-28; the forge holds no review of it, the verdict being in the ledger alone.
- NARRATIVE: The statistics tasks 2 and runs 4 cover the wave brigade_w66, B297 included; files, insertions and deletions cover the branch of B343 against main.
- NARRATIVE: B297, the other task of the wave, is still running: its build stopped at the soft limit, 75 turns of 75, 45 min 31 s, 10.11 USD, and the ledger collected holds no pull request for it.
- NARRATIVE: To watch in the next wave: the first edit came at turn 23 of 45 for B343 and at turn 31 of 75 for B297; the collections do not say what those turns read.
- NARRATIVE: Not collected: the text of the diff, the body of pull request 504 and the reasoning of the review; the sampling below rests on the size of each file and on the SPEC lines of the task.
- SAMPLING: brigade/git/holds_every_commit.py (+31): it decides that a rewritten commit is safe to lose; check that a merge commit, which git cherry lists under neither mark, counts as held by ancestry alone.
- SAMPLING: brigade/tick/read_unproposed_branches.py (+83): it opens removal to branches no pull request proves; check that PROJECT.MAIN, the branches the ledger records and those a worktree holds are left out.
- SAMPLING: brigade/tick/read_leftovers.py (+79 -25): check that a project on a forge whose pull requests could not be read yields no branch heading none.
- SAMPLING: brigade/collecting/read_stale_branches.py (+11 -33): the largest deletion outside the tests, while the task rules the scans stale_branches and worktrees unchanged.
- SAMPLING: brigade/tick/build_snapshot.py (+29 -5) and brigade/tick/decide.py (+17 -1): check that a signal already in the ledger is not recorded again, as a second recording would undo its dismissal.

## Tester steps

| # | test |
| --- | --- |
| 1 | Before the steps below: merge pull request 504 and pull main in the main checkout, as the tick runs from there. The timer ticks every five minutes and may remove a test branch before you look: run the dry run right after creating the branch. |
| 2 | Old branch without a pull request: run GIT_COMMITTER_DATE=2026-12-01T00:00:00Z git branch b343-old origin/main~1, then brigade tick --dry-run. Expected: b343-old is among the leftovers and its removal among the decisions. After the next real tick, git branch --list b343-old prints nothing. |
| 3 | Recent branch on an old commit: run git branch b343-recent origin/main~1, then brigade tick --dry-run. Expected: b343-recent is named nowhere, as it was created less than seven days ago. Delete it with git branch -D b343-recent. |
| 4 | Branch held by a worktree: run GIT_COMMITTER_DATE=2026-12-01T00:00:00Z git branch b343-held origin/main~1, then git worktree add --no-checkout /tmp/b343-held b343-held, then brigade tick --dry-run. Expected: no decision removes b343-held as a branch heading no pull request. Clean up with git worktree remove --force /tmp/b343-held and git branch -D b343-held. |
| 5 | Branch git can no longer date: run git branch b343-undated origin/main~1, then git reflog expire --expire=now b343-undated, then brigade tick --dry-run. Expected: the decisions hold a signal undated_branch and no removal of b343-undated. |
| 6 | Signal recorded once: keep b343-undated through two real ticks, then run brigade inbox list --json. Expected: one signal undated_branch:brigade:b343-undated:<head>, count 1, whose evidence says git no longer holds the date of the last move. Dismiss it, wait for one more tick: it stays dismissed. Delete the branch with git branch -D b343-undated. |
| 7 | Merged branch rewritten by a rebase: if integration/brigade_w5 is still in the clone, run git cherry 5ff69cdd integration/brigade_w5, which prints - 48537f8f, then brigade tick --dry-run. Expected: its removal is among the decisions, unless a live run, a lock or uncommitted changes hold it. |
| 8 | Documentation: open wiki/Tick-and-scheduler.md, section What a tick does, and the table of kinds of wiki/Inbox.md. Expected: the first gives the conditions of removal of a branch heading no pull request and names the patch-id; the second has a row undated_branch with its fingerprint. |
