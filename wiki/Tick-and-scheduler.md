What a tick does with the facts it reads, from launching the tasks of a wave to reviewing, repairing and rebasing their
pull requests, starting waves and pausing them on the quota, and how `brigade scheduler` fires the tick every five
minutes.

## Commands

```
brigade tick --once         # one tick, or the watch alone while the tick is asleep, under the lock $XDG_STATE_HOME/brigade/locks/tick.lock
brigade tick --once --log-file <file>   # the same, its stderr appended to <file>, its directory created, nothing printed
brigade tick --dry-run      # the snapshot, the decisions and why each task, wave and candidate waits, applied to nothing
brigade tick --loop         # a tick at once, then one every five minutes, each the watch alone while the tick is asleep, until SIGTERM or SIGINT
brigade scheduler install   # install what fires brigade tick --once every five minutes
brigade scheduler status    # the scheduler, the last tick and its sleep, the parked and blocked waves and the parked tasks
brigade scheduler wake      # wake a tick asleep, which runs in full at the next firing
```

Every mode prints text or, with `--json`, a JSON document.

## What a tick does

A tick builds a snapshot of the facts, plans the actions they call for and applies them, round after round until the
plan is empty or ten rounds have passed. Among those actions, it:

- runs the due studies, as [Studies](Studies.md) says;
- starts a wave for each project whose `POLICY` sets `WAVE_START` to `auto`;
- carries each task of an open wave from its launch to its merge, as below;
- names, on a line `to merge: <command>` and in `merge_commands` with `--json`, each merge a project of `FORGE none`
  leaves to the user, which brigade never runs: the plan of a request into the main branch, until its corpus holds the
  `MILESTONE` of the request, as [Waves](Waves.md) says; a task under `AUTO_MERGE none`; the branch of a milestone into
  the main branch;
- blocks every running wave on the quota and parks it on the forge account, parks the wave of a run whose AI
  client lost its login, and resumes it;
- removes the local branch of an integration branch the ledger records, and its worktree with it when one stands,
  once the branch has nothing left to do: the branch of a milestone once the ledger holds its `milestone.closed`, the
  branch of a wave once it holds its `wave.closed` or its `wave.cancelled`;
- removes what the merges leave behind: each local branch the scan `stale_branches` signals, every pull request of its
  head branch merged or closed, with its worktree when one stands, and each worktree the scan `worktrees` signals, its
  branch gone or its head detached with no live run;
- removes each local branch that heads no pull request, in any state, once the main branch of the project contains its
  head, no worktree holds it, the main checkout included, and it has not moved for seven days.

For a branch heading no pull request, the main branch is `MAIN` as the forge holds it, fetched at each read, or the
local `MAIN` for a project of `FORGE none`, where every local branch heads none. It has not moved for seven days when
the newest entry of its reflog, which git writes when the branch is created as when it moves, is more than seven days
old, whatever the date of its head commit. `MAIN`, a branch the ledger records for a milestone or a wave, and every
branch of a project whose pull requests could not be read are left alone. A branch that fails one of these conditions
stays and is named nowhere, with one exception: a branch kept only because its reflog holds no entry any more, git
dropping them after 90 days by default, is signalled once in the inbox as `undated_branch`, as [Inbox](Inbox.md) says.

The branch of an active milestone or of an open wave is never removed, nor the branch on the forge. Any other branch or
worktree to remove is kept while one of these holds, and the tick names a kept branch with its reason and its head
once, on stderr, in `brigade tick --dry-run` and as a `branch.kept` event of the ledger, and again only once its reason or its
head changes; a kept worktree with no branch is named nowhere:

| Reason | When |
|---|---|
| `a commit outside the merged pull request` | a commit of the local branch did not reach the forge. A commit reached it by ancestry, or by its patch-id, as `git cherry` compares them, when a rebase rewrote it; a merge commit, by ancestry alone. For a milestone or a wave branch, it is looked for in the head of its merged pull request and in `origin/` the branch it merges into: the main branch for a milestone branch, the branch of its milestone for a wave branch. For a stale branch, it is looked for in the heads of its pull requests and in the branch a merged one went into, while the forge holds it, and by ancestry on every remote branch |
| `a live run` | a run is live on its worktree |
| `a lock` | git lists its worktree locked |
| `uncommitted changes` | its worktree holds uncommitted changes, which a forced `git worktree remove` would lose |
| `the main checkout` | the stale branch is the one the main checkout stands on |

A worktree a brigade command creates for its own work under the state or the cache directory of brigade, that of
`brigade plan record`, `brigade run`, `brigade project add`, the proof of a head, the publication of a task or a
milestone report and an answer written to a file, is created locked with a reason naming the command or its work, and
that command removes it: the tick keeps it while the command works, and one a crash left stays locked, kept and named
by the scan `worktrees`.

An integration branch whose pull request the forge cannot read because the forge no longer holds the branch it merges
into is recorded once, as a `branch.base_gone` event of the ledger: from then on the tick reads no pull request for it
and checks its head against the main branch of the project, writing no error at the ticks that follow.

The worktree of a task is not an integration worktree: it is removed once the pull request of its task is merged or
closed, as below, and a parked task of a closed wave keeps its worktree and its commits.

### When the tick sleeps

A tick that has nothing to do stops running in full. At its end, each tick is one of three things:

| The tick ended | When | Falls asleep after |
|---|---|---|
| with nothing left | no wave is open, no run is live, no pull request of a milestone branch is open, and nothing keeps it awake | 3 ticks in a row |
| awaiting the user alone | something is left, nothing keeps it awake, and every open wave and every open pull request of a milestone waits for an act of the user or an instant the watch holds | 12 ticks in a row, each with nothing left or awaiting the user alone |
| kept awake | brigade or a machine still has something to do | never: both counts start again |

An act of the user is the merge of a pull request ready for them; the merge command of a project of `FORGE none` under
`AUTO_MERGE none`; the merge of the plan of a request of a project of `FORGE none`; `brigade wave resume` on a wave
parked for any reason but the forge account; `brigade wave requeue` on a parked task; the answer to an open question
that holds a queued task. A wave blocked on the quota waits for its
`resume_at`, and an [action on hold](#an-action-on-hold) for its next retry: the watch holds both instants. A check of the pull request of a milestone that concluded neutral or skipped does
not hold its merge back: only one that failed, timed out or failed to start does.

What keeps the tick awake is a live run; a run to launch, one the slots hold included; a pending check on a head it
follows; a merge, a rebase, a branch to cut or a report of its own to do; an action that failed, for each of its first
three failures in a row; a wave parked on the forge account; a study or an order that is due; a state, a stall or a
signal recorded for the first time; a command that changed something while the tick ran. What only repeats does not: a
connector that records nothing new, a stall the inbox already holds, a launch held as at the tick before by anything
but the slots, an action on hold and its retry that fails with the same error.

While the tick is asleep, each firing runs **the watch** in place of a full tick. It never calls the API of the forge:
it runs `git ls-remote` on the remote of each active project on a forge, reads the same refs in the clone of a project
of `FORGE none`, and wakes the tick when it finds one of these causes:

| Cause | What woke it |
|---|---|
| `ref` | `MAIN`, or the branch of an active milestone, of an open wave or of one of its tasks, moved, appeared or went since the last full tick |
| `due_time` | a study or an order is due, a wave blocked on the quota or a study parked on it reached its `resume_at`, a task passed `stall_after` with no stall signalled, or the next retry of an action on hold has come |
| `config.toml` | the file differs from the one the last full tick read |
| `day` | the last full tick is 24 hours old or more |

At any firing, a [registered tool](Install.md) gone, found again, registered elsewhere or removed wakes it as well, with
the cause `tool`. Two more causes come from the user: `command`, any command that changes something, such as `brigade request new`,
`brigade wave resume` or `brigade wave requeue`, and `hand`, `brigade scheduler wake` or its button in the
[Dashboard](Dashboard.md). A command that only reads, `brigade status` or `brigade tick --dry-run` for two, and the
reads of the dashboard wake nothing. A firing whose watch finds a cause runs the full tick at once; a tick the user
woke runs in full at the next firing, five minutes later at the latest. After a wake by `day` or by `due_time`, it falls asleep again as soon as a tick ends with nothing left or
awaiting the user alone; after any other cause, both counts start again.

> **Watch out:** a comment, a failed check or a close without a merge on a pull request moves no ref: while the tick
> is asleep, it is collected by the full tick of the day, or by the first full tick after a wake.

### An action on hold

An action of the tick that fails three times in a row with the same error is **on hold**: the tick applies it again
only once an hour has passed since its last failure, or after `brigade inbox retry <id>`. Two actions are the same when
their kind and all they act on are, and two errors when they hold the same words in the same order, a word holding a
digit standing for any other: a commit, a duration or a run id changes nothing.

| What happens to an action that failed | Its failures in a row |
|---|---|
| it fails again with the same error | one more; on hold from the third, the hour counted from the last |
| it passes | none: `tick.action_passed` is recorded |
| it fails with another error | one |
| a tick that read all the facts of its project plans it no more | none: `tick.action_unplanned` is recorded |
| a tick skips its project, or a wave, a milestone, a branch or the leftovers of it, for a login that does not answer or for facts it cannot read | unchanged |
| the red or pending head of a branch holds it back | unchanged |

The hold is told by one signal `action_on_hold` of the [Inbox](Inbox.md), which the tick dismisses once the hold ends. An
action on hold keeps no tick awake, takes no build slot and none of the `study_runs`, and is counted neither among the
actions applied nor among those that failed; a task it names raises no stall, and a task whose launch is on hold is
named among the tasks not launched.

## When a registered tool is gone

Each firing starts with the [registered tools](Install.md): it names each one on stderr with its path and the PATH
entry it overrides, and each path not found. For a path gone, it searches the directories beside the first directory of
the path that exists no more, and keeps each one holding the rest of the path as an executable file: for
`/opt/node/v20/bin/node`, once `v20` is gone, `/opt/node/v22/bin/node`.

| Candidates found | What the tick does |
|---|---|
| one | registers it in `config.toml`, names both paths on stderr, records one signal `tool_replaced` |
| several | registers none, asks which one once on stderr and in one signal `tool_gone`, with the command of each |
| none | registers nothing; the signal `tool_gone` names the command to run |

Until a path gone is settled, the `PATH` is used in its place, and no red head of any project launches a repair run: the
check may have failed for want of the tool alone. The rebase of a milestone branch whose checks fail meanwhile is held in
the same way, and launches no run. What closes the question is in [Inbox](Inbox.md).

## The course of a task

| Step | What the tick does | Task state |
|---|---|---|
| launch | cuts a worktree for each startable task of an open wave and launches a detached build run of `build-task` | `running` |
| pull request | follows the pull request of the task | `pr_open` when it opens |
| preflight | once every required check run completed, runs the preflight `review-pull-request` on the pull request; no failing check moves the task on | `verifying` |
| review | starts a detached run of the slot `review`, of `review-pr`; its `task.verdict` decides | `verified` on `pass`, `changes_requested` on `changes` |
| repair | starts a detached run of the slot `remediate`, of `remediate-pr`, or of the slot `build` for a failing check | `fixing`, back to `pr_open` on a push |
| rebase | rebases a pull request behind its base once its required check runs all passed and the heads of its branch and of its base are green; a conflict starts a run of the slot `rebase`; a red head launches one run of that slot repairing it, a red main branch on `fix/repair-<main>-<commit>` with its pull request, a red milestone branch in place | back to `pr_open`, or `fixing` |
| merge | merges a verified pull request into the branch of its milestone, never into the main branch, then removes the task's worktree once its pull request is merged or closed | `merged` |

The procedure of each run is the one brigade ships, or the one the key of its slot (`build`, `review`, `remediate`,
`rebase`) of the table `[procedures]` of `config.toml` names in its place.

## Why a task is parked

| `task.parked` reason | When |
|---|---|
| `pull request closed` | its pull request closes unmerged |
| `setup failed` | the setup of its worktree fails; the worktree and the branch stay in place |
| `run dead: <run>`, or `run not started` | it is `running`, has no pull request, and no live run names it |
| the rounds | it passes the `REPAIR_ROUNDS` of the project's `POLICY`, 2 by default |
| the run and its question | a run of the slot `remediate`, `build` or `rebase` ended on `brigade-end: blocked` |
| `blocked by` and the citing entity | it is queued in an open wave and a live blocker cites it |

> **Watch out:** the tick never queues a parked task again by itself: `brigade wave requeue`, as [Waves](Waves.md)
> says.

## Quota blocks, forge-account and client-login parks

| Cause | Reason | Resumed |
|---|---|---|
| a run finished on the `error_class` `rate_limit`, until its `reset` has passed | `quota` | by the first tick past `resume_at` |
| a login of `[forge_accounts]` that does not answer, after a `forge_account.unavailable` in the ledger or a failed preflight `wave` | `forge_account` | by the first tick to which every login answers again, or at once by `brigade wave resume` |
| a run of the wave finished on the `error_class` `authentication`: its AI client could not sign in | `client_login` | by `brigade wave resume <wave>` alone |

The tick launches no run of a parked or blocked wave.

A wave parked on the forge account resumes by itself once the account answers: there is nothing to run. Home, under
Needs you, and `brigade status` say which login does not answer, since when and why. After the resume they say how long
the wave was parked and that it resumed by itself, until you dismiss that notice: the button Dismiss of Home, or
`brigade notice dismiss <notice>`, the command `brigade status` names.

> **Watch out:** no tick sends again a token the forge refused: repair that login (`gh auth login`), then run
> `brigade wave resume <wave>`, the command the stderr of the tick, Home and `brigade status` give. Sending it again
> and again would make GitHub refuse every authentication of the account for a while. With no wave parked, repairing
> the login is enough: it gives another token, which the next tick asks the forge about, and the projects are served
> again once it answers. If the forge accepts the same token again, run `brigade wave resume` with no wave named.

> **Watch out:** a wave parked on the client login stays parked until you sign in to the client again (`claude auth
> login`, or `claude setup-token` and `CLAUDE_CODE_OAUTH_TOKEN` for unattended jobs) and run `brigade wave resume
> <wave>`. The tick records the park once and names on stderr the wave and the command to run.

## The scheduler

`brigade scheduler install` chooses the scheduler by the `scheduler` key of `config.toml`, else by a probe:

| Scheduler | Chosen by the probe when | Installs |
|---|---|---|
| `systemd` | `systemctl --user is-system-running` answers `running` or `degraded` | `brigade.service` and `brigade.timer` in `$XDG_CONFIG_HOME/systemd/user/`, the timer enabled now |
| `cron` | otherwise | the crontab line marked `# brigade scheduler install`, one argv with no shell operator: `env <variables> brigade tick --once --log-file $XDG_STATE_HOME/brigade/tick.log`, the tick creating the directory of its log, appending its stderr to it and printing nothing |
| `loop` | never | nothing: it names the `brigade tick --loop` command to keep running |

`brigade scheduler status` reports the scheduler, the last tick and its sleep, and exits 1 when the last firing, a full
tick or the watch, is older than `tick_stale_after` of `config.toml`, in minutes, 15 by default.

`brigade scheduler wake` wakes a tick asleep, as [When the tick sleeps](#when-the-tick-sleeps) says: the next firing
runs a full tick. On a tick awake it changes nothing and says so.

> **Watch out:** under `systemd`, without `loginctl enable-linger` the user manager stops with the last session, and
> the timer with it. `scheduler install` warns when `loginctl show-user <user> --property=Linger`, for the user of
> the run, does not answer `Linger=yes`.

## Details and edge cases

<details><summary>Launching a task</summary>

- The build run is launched in the worktree the tick cuts for the task, resolved as the argument of `brigade run` is,
  with the wave and the task as `--wave` and `--task`.
- A task is recorded `running` before its run is spawned. Its launch reuses the branch `<prefix>/<id>-<slug>` and its
  worktree when they exist, whatever the wave, a cancelled or a closed one included.
- On a project of `FORGE github`, the launch fetches the base of the task, the branch of its milestone or the main
  branch for a task naming none, and cuts the task branch from `origin/<base>`, its setup checking that
  `origin/<base>` is an ancestor of `HEAD`. A project of `FORGE none` keeps its local base.
- On a project of `FORGE github`, the tick reads the tasks of a wave and what is implemented at the branch of its
  milestone as the forge holds it, fetched at each read, never at the local branch of the clone. A project of
  `FORGE none` keeps its local branch.
- An existing task branch that does not descend from that base is rebased onto the head of the base before the setup
  once both heads are green, with or without a pull request; its setup then checks that the base is an ancestor of
  `HEAD`, and the brief names the branch as put on the head of the base. A rebase stopped on a conflict is aborted, and
  the tick starts a detached run of the slot `rebase` in the worktree of the task, with the arguments `task` and
  `base` and no `pr`, the task staying `running`. Once that run ends done, the next tick launches the build run; a run
  that ends blocked parks the task on its question.
- A head is green once one of its proofs passed whole: the required check runs of the forge on its commit, the record
  of `brigade build check` of the task at that commit, or the record the tick kept for that commit. A required check
  run pending on the commit is waited for. A head with none of them is checked by the tick on a checkout of its
  commit: the steps of the recipes `setup` and `acceptance` of the project and the checks of the corpus, as
  `brigade build check` runs them,
  written to `<state root>/commit-checks/<project>/<commit>.json`, each command with its exit code, and each registered tool with its path
  and whether it was found; a later tick reads that record and runs nothing again on that commit, except a red one
  obtained with other registered tools than the ones of the tick, which it runs again. A green one is kept.
- A red base holds the launch: the task is not launched while the head of its base is red, the tick names on stderr
  at each tick the base, its commit and the command that failed (`@TASK.T7 waits: integration/M4 is red at 8885daa,
  `make test` failed`), and `brigade tick --dry-run` names it in its decisions. The red head launches one detached run of the
  slot `rebase` that repairs it, one per red head whatever the tasks waiting on it, launched again neither while it
  lives nor once it ended blocked, its question named on stderr at each tick. The launches resume at the tick that
  reads the head of the base green.
- A task branch whose head is red is built as it stands: the tick rebases nothing, its setup checks no ancestry, and
  the brief names each command that failed at that head and tells the build to repair those failures first and not to
  rebase the branch. The brief carries the entity of the task as it reads on `origin/<base>` whenever it differs from
  the one of the worktree, marked as the one that prevails.
- The tick follows the pull request of each task past its launch, read as the login of the key `cli` of
  `[forge_accounts]`. The worktree of a task is never removed while a run holds it.

</details>

<details><summary>When a dead run parks a task</summary>

A `running` task with no pull request that no live run names in its wave and task is parked, `task.parked` with the
reason `run dead: <run>`, the last run naming the task, or `run not started` when no run names it. A run rate-limited
and not resumed since, or a rebase run ended done, does not park the task; a run resumed after the quota reset that
dies before it records a `run.finished` does.

</details>

<details><summary>The check runs the tick reads</summary>

- The check runs of the required checks alone count, for a head, a merge, a catch-up, a rebase, a check repair and the
  preflight. The list is read on the forge, from the rules of the branch and its older branch protection, or else from
  those of the main branch of the project: [The check runs that count](Projects.md#the-check-runs-that-count).
- A required check that did not run on the head of a pull request leaves that head pending while a job of its commit
  runs: a check run or a workflow run not completed, a check suite queued with no check run counting for nothing. Once
  a minute has passed since the head and no job runs, the head is blocked: neither the record of
  `brigade build check` nor the checks the tick runs on a commit stand for the missing check, and no repair is
  launched. It is read again at each tick, and leaves that state once the check ran or is no more required.
- A required check that never started is a wrong setting of the forge or of its workflow: one signal of the
  [inbox](Inbox.md) per project and check names it.
- On a branch with no pull request, a required check that did not run leaves the head proven as a head with no check
  run.
- An optional check run that concluded `failure`, `timed_out` or `startup_failure` on a head the tick reads, a
  milestone branch with no pull request included, is one line of its log (`brigade: the optional check docs concluded
  failure on pull request 12`), and one signal of the [inbox](Inbox.md) per project and check at its first failure.
- Each tick that reads a project whose main branch requires no check, every check run counting, writes one warning
  naming the project and the two ways out.

</details>

<details><summary>Preflight and review</summary>

- The preflight runs on the pull request a task in `pr_open` opened, once every required check run completed (at least
  one, unless the project declares `CHECK_RUNS none`), and for each head once. It records its findings in
  `task.preflighted`.
- On a task in `verifying` whose pull request is open, the tick starts a fresh review run in the task's worktree, with
  `pr` and `task` as its arguments, unless a run holds the worktree.
- The verdict counts once a `task.verdict` is recorded at the head of the pull request.
- A review run that ends with no verdict at that head leaves the head unjudged: the tick launches the review again on
  the same head, with no `task.state` and no repair round, while the review runs of the task since its last preflight
  number at most `REPAIR_ROUNDS` of the `POLICY` of its project, 2 by default. Past them, it parks the task with the
  reason `<n> review runs without a verdict: <run>, …`. A review run that ends on `rate_limit` or `authentication`
  counts as none: its wave is parked or blocked, and the review is launched again once the wave is resumed. The same holds for a
  head delivered without a forge.
- A task in `verifying` whose pull request head is no longer the head of its last `task.preflighted` moves back to
  `pr_open`, where the preflight of the new head opens the next review.
- A task in `pr_open` whose preflight failed on a finding other than `ancestry` and `checks` moves to
  `changes_requested`, those findings as its reason.

</details>

<details><summary>Repair rounds</summary>

- A repair run starts on an open pull request whose head the last preflight judged, and when no run holds the task's
  worktree.
- A task in `changes_requested` starts a run of the slot `remediate`, which answers through
  `brigade remediate context|reply`.
- A task whose preflight found a failing required check starts a run of the slot `build` whose brief carries the build
  brief of the task and the last 200 lines of the log of each failing required check. An optional check run launches
  no repair, and the brief names none.
- Each launch records the task `fixing` and counts one round. A run that ends without a push leaves the task `fixing`,
  and the next tick launches it again. A push moves the task back to `pr_open`.
- A run that ends on the `error_class` `rate_limit` or `authentication` never reached the model: its launch counts no
  round.
- A run of the slot `remediate`, `build` or `rebase` that cannot go on without a ruling pushes nothing and ends on
  `brigade-end: blocked`, its question on the lines above: the next tick parks its task whatever its rounds,
  `task.parked` naming the run and that question.

</details>

<details><summary>Rebasing a pull request behind its base</summary>

- A task whose open pull request is behind its base, from `pr_open` to `fixing`, is rebased by git when
  no run holds its worktree, and waits for the next tick otherwise.
- The catch-up waits while a required check run of the pull request is pending, failed or never started, and while the
  head of the base is red or pending: the tick names on stderr at each tick the red base, its commit and the command
  that failed (`the catch-up of @TASK.T7 waits: …`), and the red head launches the one run that repairs it.
- Under the lock of the project's worktrees, the tick fetches the base, rebases the worktree onto it and pushes
  with `--force-with-lease` on the head it read, as the login of the key `cli` of `[forge_accounts]`. It then records
  `task.rebased`, the head before and after and that login, and moves the task back to `pr_open`.
- On a conflict it aborts the rebase and starts a detached run of the slot `rebase`, of `rebase-on-base`, which works
  through `brigade rebase context|done`. The launch records the task `fixing` and counts no round, whatever the rounds
  the repair runs spent.
- A task behind whose entity was amended on its base, the branch of its milestone or the main branch for a task naming
  none, since its pull request opened is rebuilt instead: a run of the slot `build` delivers it to the amended entity.
  The launch records the task `fixing` with the reason `the entity of the task amended on <base>` and counts no round,
  whatever the rounds spent and whatever the outcome of the rebuild before it.

</details>

<details><summary>Rebasing the branch of a milestone</summary>

- The tick rebases the branch of a milestone onto the main branch once the main branch has outrun it, and only
  once the head of the main branch and the head of the milestone branch are green, proven as at the launch of a task.
  A red head holds the rebase, is named on stderr at each tick (`the rebase of <branch> waits: …`) and in
  `brigade tick --dry-run`, and launches one detached run of the slot `rebase`: a red main branch is repaired on a
  branch `fix/repair-<main>-<commit>` cut from its head, whose pull request into the main branch the user merges; a red
  milestone branch is repaired in place in its worktree, with no rebase, and pushed with a lease once its tests pass.
- Every rebase of the tick, of a milestone or task branch, is `git rebase --fork-point`: it replays only the commits
  the branch holds past the head of its base it was last cut from or rebased onto, read from the reflog of that base.
  When the reflog no longer holds that head, git falls back to the merge base.
- A conflict is aborted and handed to a detached run of the slot `rebase`.
- A milestone branch git rebased cleanly is checked before it is pushed: in its worktree the tick runs the steps of
  the recipe `setup` of the project, then those of its recipe `acceptance` and `awawa fmt --check .` and `awawa lint --strict .`, as
  `brigade build check` does, and writes the result to the record of that commit. A failing one pushes nothing: the
  rebased head stays in the worktree and a detached run of the slot `rebase` repairs it there, then pushes it once its
  tests pass. While a registered tool is not found, a failing one launches no run: the tick names the branch as waiting,
  keeps the result as `<milestone head>-onto-<main head>.json` and rebases it again once a tool or a head changes.
- Each launch of that run is recorded as `milestone.rebase_launched`, with the run and the commits the main branch
  and the milestone branch stood at. A run that ends `blocked` holds the rebase of its branch while both heads stand:
  the tick plans none and names the branch and the question on stderr at each tick. Once the main branch or the
  milestone branch has moved since that launch, the next tick rebases the branch again. A blocked run whose launch
  recorded no heads, launched before brigade recorded them, holds nothing.
- No command names a milestone to rebase it again: `brigade wave requeue` takes a wave and a task, and
  `brigade rebase context|done` the pull request of a task. A push to the milestone branch releases the hold.
- The rebase goes on after the report, while the pull request of the milestone into the main branch is open: the
  same rebase, check before the push and hold, replaying the commit of the report and the commit `STATUS reached`
  with the rest of the branch. The body of the pull request stays the report; the next tick retitles it from the
  head pushed. Once that pull request is merged or closed, the tick no longer reads the branch to rebase it.
- No rebase is planned for a wave that is parked or blocked, or whose rebase run lives or ended blocked; a blocked rebase run
  parks its wave on its question.
- `brigade wave resume` answers every rebase run of the wave that ended blocked before it, one that ended while the
  wave was parked on another question included: only a rebase run that ends blocked after the resume parks the wave
  again. The resume the tick records after a quota reset answers none.

</details>

<details><summary>A failed action, and the waves a tick reads</summary>

- An action that fails is recorded as `tick.action_failed`, with the action, all it acts on and the error, as
  [Ledger](Ledger.md) says. The tick applies the actions that follow it, never applies it again in the same tick and
  undoes nothing, the next tick planning again from the facts until the action is [on hold](#an-action-on-hold).
- A line recorded before it named all it acts on is read, and counts for no action.
- A last failure dated after the tick, by a clock put back, holds nothing back.
- The waves are the open waves of the ledger, each with the tasks its `wave.started` names, in that order, read from
  the project corpus at the branch of the open milestone holding every task of the wave, or at the main branch. A wave whose pull requests the forge fails to read is skipped, named on
  stderr, and the tick serves the others.

</details>

<details><summary>Starting and closing waves</summary>

- The tick starts a wave, as `brigade wave start <project>` does, for each registered project not `paused` whose
  `POLICY` sets `WAVE_START` to `auto`, when at least one candidate lies outside every open wave. `auto` is the default
  when no `POLICY` names the project; `ask` leaves the start to the user.
- The wave takes every candidate, the `SLOTS` of the project bounding the live build runs alone.
- A project whose tasks cannot be read is skipped, named on stderr.
- The tick cuts no branch for a wave, opens no pull request for it and merges none. Once every task of a wave is
  `merged` or `parked`, it records `wave.closed`, with no pull request.
- Once no task of a milestone at its branch is `draft` or `todo`, a parked task being `todo`, and no wave of it is
  open, the tick runs the study `milestone-report` and records `milestone.reported`; that run commits the report on
  the branch of the milestone, then `STATUS reached` on the `MILESTONE` in a commit of its own, pushes both and opens
  the pull request of the milestone into the main branch, the report as its body. The milestone is reached when the
  user merges that pull request: the tick sets `STATUS reached` nowhere else, neither on the main branch nor at
  `milestone.closed`. On a project of `FORGE none` both commits land on the branch and no pull request opens.
- `brigade tick --dry-run` names the tasks that hold the pull request of a milestone in the `open_tasks` of the
  milestone.
- A task `draft` or `todo` whose `MILESTONE` is `reached` at the main branch is served never: the tick starts no wave
  holding it and names the task and the milestone on stderr at each tick.
- A milestone is served by its `STATUS` and ordered by its `AFTER`: a `planned` milestone is served never, and an
  `active` milestone one `AFTER` of which is not `reached` at the main branch is not served, a cycle of `AFTER`
  serving none of its milestones; the tick cuts no branch of it, starts no wave of it and names it with its `AFTER`
  not reached on stderr at each tick. A wave of it already open goes to its end. An `active` milestone with no
  `AFTER` is served.
- A `todo` task whose latest wave is closed and parked it on the question of a run that ended `blocked` enters no new
  wave until its entity at the branch read differs from the one that wave read, or `brigade wave requeue` queues it;
  the tick names the task, its wave and the first line of its question on stderr at each tick.
- For a task naming no milestone, once its pull request is ready to merge or the task is parked, the tick runs the
  study `task-report` and records `task.reported`; that run commits the report on the branch of the task and
  replaces the body of its pull request with it. The user merges that pull request into the main branch.
- The patterns of a request go delivered at `milestone.closed` of the milestone it was planned into.

</details>

<details><summary>Quota blocks in detail</summary>

- A quota block records `wave.blocked` with the reason `quota` and `resume_at`: the first instant after the tick's clock
  at the hour and in the timezone of the result's `reset`, or that clock plus 30 minutes when `reset` is null. The task
  of a build run moves to `blocked:quota`.
- A wave started during a quota block is blocked until the same `resume_at`.
- The forge-account park and the client-login park record `wave.parked`, which carries no `resume_at`.
- The first tick past `resume_at` records `wave.resumed` for the wave and resumes the run of each `blocked:quota` task as
  its next segment, through `resume-argv` with the session of its last segment, or as a fresh launch from its progress
  file when the client adapter declares no resume. Only a segment that wrote its `result.json` counts: a segment
  directory left without one, by a segment that failed before or while it ran, is run again under its number. It moves the task back to `running` with the reason `resumed after
  the quota reset`: that resume ends the stop, and only a later `run.finished` on `rate_limit` blocks the task again.

</details>

<details><summary>Forge-account parks in detail</summary>

- While a wave is parked on `forge_account`, or a `forge_account.unavailable` no answer followed is in the ledger, the
  tick asks the account before it decides on any wave. It first asks for the token of each login `[forge_accounts]`
  binds, once per login whatever `forge_attempts` says, which reads the keyring of the machine and sends nothing. Once
  every token is given, it asks the forge, once per login, which account the token is of.
- What it finds of a login that does not answer is one of three: its token is not given, or not in time; the forge is
  out of reach; the forge refuses the token, by an HTTP 401, by an HTTP 403 that names no rate limit, or by naming
  another account. The first two are asked again at the next tick. A refused token is sent by no tick before `brigade
  wave resume`; while a wave is parked, its login is not asked either, whatever token it gives.
- While a login does not answer, the tick launches no run of the waves parked, asks for the token of that login no more,
  records no further `forge_account.unavailable` nor `wave.parked` for a wave already parked, and goes on with the rest
  of its work. When that login is the one of the key `cli`, it skips the projects on a forge, which it reads as that
  login, and names each on stderr.
- Once every login answers, it records `wave.resumed` with the reason `forge_account` and `by_tick` for each wave so
  parked, and plans their tasks in the same tick. A wave started afterwards is not parked for what came before.
- The waves one tick resumes stand in one notice, named after the instant of the resume, `20261227T141500Z`.
  `brigade notice dismiss <notice>` records `notice.dismissed`, and the notice is shown no more; a later park and its
  resume make a notice of their own. A notice that is not shown exits 1 naming it.
- What the last tick found, how many `forge_account.unavailable` the account has answered since, and a SHA-256 digest
  of each token refused, never the token, are held in `forge-account.json` at the state root: no clock is compared, so
  an event dated in the future parks nothing for good.
  `brigade tick --dry-run` reads that file and asks the account nothing.

</details>

<details><summary>Client-login parks in detail</summary>

- The `claude-code` client adapter classifies `authentication` an error result whose message names `Failed to
  authenticate` or `auth login`, as when its login reached its time limit and cannot be renewed. The `vibe` adapter
  recognises no login failure and reports it as `execution`.
- A run that ends on `authentication` spends no repair round, is no dead run to park, and ends no review of the head
  it was launched on.
- The tick records `wave.parked` with the reason `client_login` for the wave of such a run, once,
  and writes on stderr `brigade tick: the wave <wave> parked: the login of its AI client is lost; sign in to the
  client again, then run brigade wave resume <wave>`. Until then it plans no action on the task of that run.
- Once `brigade wave resume <wave>` records `wave.resumed` with the reason `client_login`, the next tick launches the
  task again from the state it holds: a build run anew for a task `running`, a repair for a task `fixing`, a review for
  a task `verifying`. A run that fails to authenticate after the resume parks the wave again.

</details>

<details><summary>The modes of <code>brigade tick</code></summary>

- `tick --once` takes the lock without waiting: when another tick holds it, it writes one line naming the lock on
  stderr, writes nothing and exits 0. Otherwise it writes the heartbeat `$XDG_STATE_HOME/brigade/tick.json`
  atomically: `schema_version`, `ts`, `duration_ms`, `actions_applied` and `actions_failed`.
- Just before its heartbeat, a full tick, of `--once` or of `--loop`, replaces `tasks-not-launched.json` beside it:
  `schema_version`, `ts`, the instant of the tick, and `tasks`, the tasks it did not launch, each with its `project`,
  its `wave`, its `task` and its `cause`, computed by the function `--dry-run` prints them from. A tick that stands down
  and `--dry-run` leave the file as it is. `brigade status --json` holds it as `tasks_not_launched`, null without a file
  it can read, and Home reads the causes there. Home runs `brigade tick --dry-run` on the button of its block
  Next tick alone.
- `--dry-run` takes no lock and writes neither the heartbeat nor a tick trail, its records going to the trail of a
  command.
- `--dry-run` prints, after its decisions, the tasks not launched: each queued or parked task of an open wave that the
  plan launches nothing for and that the tree of its wave does not hold implemented, with the first cause that holds,
  in this order: its wave is blocked or parked, a wave the plan blocks or parks in the same round among them; the task
  is parked, with its reason; an `AFTER` neither merged in the wave nor implemented at its tree; a live blocker; its
  launch on hold, with its number of failures and its next retry; no free build slot, with the slots used and `SLOTS`.
  The plan of the launches reads the same function, so a task it names is one the tick does not launch. An action on
  hold is left out of the decisions. Then one line per blocked or parked wave, as `wave show` prints it, and each
  candidate wave the plan starts no wave for, with its cause: the policy of its project asks before a wave start,
  `WAVE_START`, or the branch of its milestone is rebased or cut in this round. `--json` carries them as
  `tasks_not_launched`, `halted_waves` and `waves_not_started`.
- `--loop` reports each tick on stderr; a signal lets the tick under way finish, then the loop exits 0 with the number
  of ticks attempted, stand-downs included.

</details>

<details><summary><code>brigade scheduler install</code> in detail</summary>

- The probe runs without the `scheduler` key or without `config.toml`.
- `systemd` reloads the user manager after writing the units, then enables the timer now. Its linger warning goes in
  the `warnings` list of its document and one line of its text; the exit code stays 0.
- `cron` replaces its marked line, keeping every other line, and discards the stdout of each tick, the heartbeat
  keeping the last tick.
- The unit and the cron line run the brigade that installed them with the `PATH`, `XDG_CONFIG_HOME`, `XDG_STATE_HOME`
  and `XDG_CACHE_HOME` of the install, the registered tools left out of that `PATH` and read at each tick, escaped for systemd or quoted for the shell and cron.
- Run again, it leaves one pair of units or one line.

</details>

<details><summary><code>brigade scheduler status</code> in detail</summary>

It reports the scheduler installed or `none`, its unit files or cron line, the next activation of the timer, the last
tick read from the heartbeat, the parked and blocked waves with their reason and their `resume_at`, and the parked tasks of the
open waves with their wave and their reason; it resumes no wave.

- **The sleep** — for a tick asleep, since when, after how many ticks and why, one `awaits` line per act or instant it
  waits for, each pull request awaiting a merge named by its project and its number, and the command that wakes it.
  `--json` holds them under `sleep`: `asleep`, `null` when awake, `woken_at` between a wake and the full tick that
  follows it, `last_watch` and `watch_failures`. `brigade status` says the same.
- **A project the watch cannot read** — one `unwatched` line, with its error and since when. It wakes nothing: the
  watch reads the other projects, and reads it again at the next firing.
- **The exit code** — 1 when the last firing, a full tick or the watch, is older than `tick_stale_after`, or when no
  tick ever ran while a scheduler is installed, and 0 otherwise: a tick asleep whose watch runs is not stale, nor is
  a tick woken before its first full tick.

</details>

<details><summary>The record of the sleep</summary>

- `$XDG_STATE_HOME/brigade/sleep.json` holds both counts, the sleep, the refs and the digest of `config.toml` the last
  full tick read, the due times and the failures of the watch. A full tick reads the refs when it starts, once the
  forge account is settled: a ref that moves while it runs wakes the watch that follows.
- `brigade tick --once --json` prints the mode `watch` for a firing that ran the watch alone, with `asleep_since`. The
  heartbeat keeps the last full tick.
- The ledger records `tick.slept`, `tick.woken` and `tick.watch_failed`, as [Ledger](Ledger.md) says.

</details>
