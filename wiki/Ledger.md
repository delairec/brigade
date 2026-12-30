Where brigade records its events and how `brigade ledger` summarises them: an overview, a task, a project, the
turn budgets and a comparison of two ranges of days, or of one range with reference figures.

## Views

```
brigade ledger                                        # events by name, first and last instant, runs and segments by outcome
brigade ledger --task <id>                            # the runs of a task: outcome, turns, duration, cost
brigade ledger --project <name>                       # waves, orders, pull requests, signals, patterns, constraints, the gate by week
brigade ledger budgets [--last N] [--client <name>]   # p50 and p90 turns per procedure, 20 runs by default, every client by default; turn cap per role
brigade ledger compare --range <start>..<end> --range <start>..<end>
brigade ledger compare --range <start>..<end> --reference <measure>=<value> ...
```

Every view prints text or, with `--json`, a JSON document. `--since <n>d|<YYYY-MM-DD>` narrows the overview, `--task`
and `--project` to the events from that instant on. What happened in a wave, its cost, tokens, turns and events, is
printed by `brigade wave show <wave> --events`, [Waves](Waves.md).

`--project` prints, after its counts, one row per ISO week in UTC of the pass verdicts, oldest first: the pull
requests the gate passed, those escaped, the escape rate, the median of the rounds to pass and each task with its
rounds; the JSON carries the rows under `gate`. The rounds to pass of a pull request are its `task.verdict` events up
to and including the first `pass`; a passed pull request is escaped once a later `task.pr_opened` carries its number
in `corrects`, written for a task carrying `CORRECTS`, [Tasks](Tasks.md).

The JSON of the overview carries `failed_actions`: the failed tick actions, `by_day` their count per day in UTC, and
`by_action` for each action its `count` and its most frequent `error`. The JSON of `budgets` carries for each role
`segment_p50` and `segment_p90`, the percentiles of the main turns of its measured segments at its latest digests,
`null` when it has none, then `history`, the `budget.applied` events of the role in the order of their `ts`, each
`{ts, before, after, direction}`, `direction` `raised` when the cap went up and `lowered` when it went down, and
`stable`, `true` when `history` is empty; `--last` and `--client` leave `history` whole. The text of both views prints
none of them.

## Comparing ranges

A range is two days `YYYY-MM-DD` in UTC, the end day included; a run belongs to the range its last segment finished in.
`compare` sets two ranges against each other, or one range against reference figures, such as a baseline measured
before the ledger existed:

| Measure                             | What the range gives                                                |
|-------------------------------------|---------------------------------------------------------------------|
| `turns_to_first_edit_p50`           | the p50 of the turns to the [first edit](Runs.md) of its runs       |
| `task_run_turns_p50`                | the p50 of the turns of its runs naming a task                      |
| `oversized_output_turns_per_launch` | the oversized output turns per segment reporting them, two decimals |

`--reference` is repeated once per measure, for example
`--reference turns_to_first_edit_p50=23 --reference task_run_turns_p50=47 --reference oversized_output_turns_per_launch=2.18`.

## Where events are recorded

Every event brigade records is one JSON line appended to `$XDG_STATE_HOME/brigade/ledger/<YYYY-MM>.jsonl`, the month
of its instant in UTC; a file is never rewritten. Each line carries `schema_version`, `ts` (ISO 8601 UTC with `Z`),
`event` and the fields that event declares in `brigade/ledger/declared_events.py`, which refuses any other name.

> **Watch out:** a run cut and resumed is one run of several segments, one `run.finished` event each: it counts once,
> by the outcome and the error class of its last segment, and is dated by it.

## Details and edge cases

<details><summary>The events of the sleep of the tick</summary>

| Event | Recorded when | Fields |
|---|---|---|
| `tick.slept` | the tick [falls asleep](Tick-and-scheduler.md#when-the-tick-sleeps) | `count`, the ticks in a row that led to it; `reason`, `nothing_left` or `user_alone`; `awaits`, each act or instant it waits for |
| `tick.woken` | something wakes it, once per wake | `cause`: `ref`, `due_time`, `config.toml`, `command`, `hand` or `day`; `detail`: the ref, the due time or the command, `null` for the others |
| `tick.watch_failed` | the watch cannot read a project, once per run of failures | `project`, `error` |

A firing that runs the watch and finds nothing records no event.

</details>

<details><summary>The events of a failed action of the tick</summary>

| Event | Recorded when | Fields |
|---|---|---|
| `tick.action_failed` | an action of the tick fails | the action, what it acts on, `error` |
| `tick.action_passed` | an action passes after a failure | the action, what it acts on, `failures`, the number of failures in a row it ends |
| `tick.action_unplanned` | a tick that read the facts of its project plans an action that failed no more | the action, what it acts on, `failures` |
| `tick.action_retry_requested` | `brigade inbox retry` asks for the retry of an [action on hold](Tick-and-scheduler.md#an-action-on-hold) | the action, what it acts on |

The action is `action`; what it acts on is `project`, `wave`, `task`, `milestone`, `branch`, `order`, `study`,
`worktree`, `run` and `segment`, null for each it does not name. A `tick.action_failed` recorded without `milestone`
and the fields after it predates them, and counts for no action.

</details>

<details><summary>Lines the views skip</summary>

A line that is not JSON, lacks its envelope or carries an unknown `schema_version` is skipped, named with its file and
line on stderr and in the document, and the command still exits 0. Lines are appended under the lock
`$XDG_STATE_HOME/brigade/locks/ledger.lock`.

</details>

<details><summary>How turns are counted</summary>

- Every summary of turns gives the runs and the segments side by side.
- A run is measured by the sum of its measured segments, partial when one of them is not measured, and kept in the
  percentiles; a run with no measured segment is unmeasured.
- The turns of a task in `brigade wave show <wave> --events` sum those of its runs, partial when one of its runs is.
- The turns to the [first edit](Runs.md) of a run add the turns of the segments before the one that edited, and are
  partial only when one of those is not measured.
- The cost and the tokens of a wave, and the duration and the cost of a task or a run, sum the `run.finished` events
  that carry them; none is printed when no event does.
- Percentiles are taken by nearest rank, and a procedure with fewer than five measured runs is marked as an estimate.

</details>

<details><summary>The profile of a segment, <code>run.profiled</code></summary>

When a segment ends, brigade reads what its client recorded of it, through the
[`recorded-acts`](Client-adapters.md) operation of its adapter and with no model, and appends one `run.profiled`:

| Field | What it holds |
|---|---|
| `finished_at` | the instant of the `run.finished` of the segment, absent when its kept `result.json` or `run.json` cannot be read |
| `reading` | `whole`; `cut`, the record stops before the end of the session; or `nothing`, and the event then holds no time and no act |
| `model_ms`, `tool_ms`, `idle_ms` | the gaps ending on a message of the model, on the result of a tool, and those after a finished turn |
| `families` | for each family the segment holds an act of: `acts`, `result_size` in characters, `tool_ms` and `cost_usd` |
| `first_context` | the tokens created at the first message, and their cost |
| `checks` | each check launched: its `kind`, `test`, `lint` or `gate`, its `outcome`, and when known its `commit`, its `duration_ms` and its `failed_command` |

- An act is one tool call, or one message of text alone. A shell call is cut into its simple commands, the first of
  each pipeline, and each of its k commands counts 1/k in its family.
- The cost of a segment is spread over its turns by their tokens, then over the acts of each turn: a computed share,
  right to about five points. The costs of the families and of the first context sum to the cost of the segment.
- The outcome of a check is `pass`, `red`, or `not_readable` when the call was killed, never read back, or shown
  through its head or its tail: `python3 -m unittest | tail -3` is not readable, nor is either check of
  `(a; b) | tail -3`. A check that a red one before it kept from running, as `b` in `a && b`, was not launched
  and is not named.
- A measure the client did not record is absent, never zero: a segment of `vibe` holds no cost.
- The tick appends the profile of each finished segment whose directory is still kept and that has none, once. A view
  dates a profile by its `finished_at`, never by the instant its line was appended.

</details>

<details><summary><code>compare</code> with an empty range</summary>

`compare` exits 1 when one of its ranges holds no finished run, and 2 unless it is given two `--range`, or one
`--range` and at least one `--reference`, or when two `--reference` name the same measure.

</details>
