What the inbox holds, how a signal is recorded, folded, listed, shown and dismissed, how a pattern is ratified or
dismissed, and how a note or the answer of a study becomes a signal.

## Commands

```
brigade note <text> [--project P]   # record a note as a signal
brigade inbox list [--all]          # the new signals, --all adding the dismissed ones, the proposed patterns, the study answers
brigade inbox show <id>             # a signal with its evidence, or a study answer
brigade inbox show <pattern>        # a proposed pattern, its title, action, target and evidence lines
brigade inbox dismiss <id>          # a signal, or a pattern with the signals it cites
brigade inbox dismiss --with-repeats <pattern>  # the pattern and the proposed patterns that repeat it
brigade inbox retry <id>            # ask for the retry at the next tick of the action on hold a signal tells
brigade inbox ratify <pattern> [--kind rule|guard|lint|schema|skill|script]
```

Every command prints text or, with `--json`, a JSON document.

## Signals

The inbox holds the signals brigade records: facts seen by a connector, a note, the answer of a study, the items of a scan. A signal is
the fold of every recording of one fingerprint:

- its count of recordings, its age since the first, and the evidence of the last;
- `new` until a dismissal, `dismissed` after it; a later recording raises its count and leaves it dismissed, unless the
  tick itself closed the signal, its fact being over: a later recording makes it `new` again.

Its id is the sha256 of its fingerprint: `inbox list` prints its first 7 characters, and `inbox show`,
`inbox dismiss` and `inbox retry` take any prefix of 4 characters or more matching one signal.

| Kind | Recorded by | Fingerprint |
|---|---|---|
| `note` | `brigade note` | `note:` and the first 12 hexadecimal characters of the sha256 of the project, a newline and the text |
| `study` | a study with a judging run whose output is `inbox` | `study:<study>:` and the first 12 hexadecimal characters of the sha256 of the Markdown rendered from the answer |
| `scan` | a study with `SLOT none` whose output is `inbox`, one signal per item its collectors print | `<study>:<project>:` and the `fingerprint` key of the item, the project empty for a study naming none |
| `check_run` | the tick, one signal per failing required check run the collector `check-runs` lists | `cr:<project>:<pull request, or branch>:<check name>:<head>` |
| `optional_check` | the tick, at the first failure of a check the forge does not require, whatever the commits and the pull requests it fails on afterwards | `optional_check:<project>:<check>` |
| `missing_check` | the tick, for a required check that never started on the head of a pull request, which stays blocked | `missing_check:<project>:<check>` |
| `review_thread` | the tick, one signal per review thread the collector `pr-threads` lists | `rt:` and the id of the thread |
| `stall` | the tick, for a task of an open wave that no run attends and no action touched for `stall_after` minutes of `config.toml`, 60 by default | `stall:<project>:<wave>:<task>` |
| `order_parked` | an order parked at one of its steps, or by the tick on a recipe the lint refuses | `order_parked:<order>:<run>`, the instant of the parking in place of the run for a refused recipe |
| `action_on_hold` | the tick, for an action that failed three times in a row with the same error, and again at each retry that fails the same way | `action_on_hold:<action>:<each thing it acts on, as name=value>:<instant of its first failure>`: a later hold of the action is another signal |
| `tool_gone` | the tick, once per path gone, for a [registered tool](Install.md) whose path is not found and that it could not register again by itself | `tool_gone:<tool>:<instant it was first not found>` |
| `tool_replaced` | the tick, for a registered tool whose path went and that it registered again at the only candidate it found | `tool_replaced:<tool>:<instant>` |
| `undated_branch` | the tick, once, for a local branch heading no pull request that the main branch contains and no worktree holds, kept only because its reflog holds no entry: git no longer holds the date of its last move | `undated_branch:<project>:<branch>:<head>` |

The tick closes the two signals of the check runs by itself:

- `optional_check` says that a check the forge does not require fails, which holds nothing: no merge, no rebase, no
  verification. The tick dismisses it once the check concluded `success` again on a commit it reads.
- `missing_check` says which required check never started and on which pull request: the setting is to be corrected on
  the forge, or in the workflow that should run the check. The tick dismisses it once no head it reads is blocked on
  that check.

[The check runs that count](Projects.md#the-check-runs-that-count) says which checks are required.

### A registered tool gone

The signal `tool_gone` names the tool and the path gone. What it asks depends on what the tick found:

- several candidates: which one replaces it, each with its command, `brigade tool add <name> <path>`. The view Inbox of
  the [Dashboard](Dashboard.md) holds one button per candidate, which does what its command does;
- no candidate: the command to run, `brigade tool add <name> <path>`, with the path of your choice.

A candidate installed or removed since is brought up to date in the same signal. The tick dismisses the signal once the
tool is registered elsewhere, removed, or found again at its path. Until then the `PATH` is used in place of the tool,
and no red head launches a repair run.

The signal `tool_replaced` asks nothing: it says which path went and which one the tick registered in its place.
Dismiss it once read.

> **Watch out:** a line the inbox cannot read stops every command, exit 1 naming its file and its number.

## Details and edge cases

<details><summary>Where signals are stored</summary>

A recording or a dismissal is one line appended under `$XDG_STATE_HOME/brigade/locks/inbox.lock` to
`$XDG_STATE_HOME/brigade/inbox/signals.jsonl`, and the ledger event `inbox.recorded` or `inbox.dismissed`, each with
the fingerprint, the kind and the project.

</details>

<details><summary>Notes, listings and dismissals</summary>

- `note` takes the project empty when none is given; a project that is not registered exits 1.
- A prefix that matches no signal, or several, exits 1 naming the candidates.
- `inbox list` prints each proposed pattern with its action and the signals it cites, then each study answer with its
  study and its project. With `--json`, its document also groups the listed signals into the families of the triage,
  by rule cited, file and check name. Each pattern of `--json` carries `title`, `target` and `recipe`, its `TITLE`,
  its `TARGET` and its `RECIPE`, null when it records none, and `repeats`, the name of the pattern its `REPEATS`
  names, null when it records none; each signal
  carries `stale`, true for a stall whose task the ledger last records merged, and `last_action`, the last action of
  the task a stall names, null for a signal whose evidence records none, and `registered_tool`, the tool of a signal
  `tool_gone` or `tool_replaced` with its candidates, null for any other.
- `inbox show` takes the id of a study answer as well, and prints the answer rendered from its entity; given the
  name of a proposed pattern, `inbox show <pattern>` prints its title, its action, its target and its evidence lines.
- A triage proposing a pattern that repeats one the registry holds names it in `REPEATS`, where the installed
  schema declares the field; its answer is refused when `REPEATS` names no pattern the registry holds.
- `inbox dismiss` leaves a dismissed signal as it is. Given the name of a `PATTERN`, it sets the pattern `dismissed` and
  dismisses every signal the pattern cites. With `--with-repeats`, it dismisses as well each proposed pattern that
  repeats it, by `REPEATS` or by a name cut at `_recurs`; its document lists them under `repeats`.
- A signal `action_on_hold` tells the action, what it acts on, its last error, its failures in a row, the instant of the
  first, the instant of its next retry and the command that retries it at the next tick. `--json` of `inbox list` holds
  them under `on_hold`, with `retry_requested`, null for a signal of another kind. The tick dismisses it when the action
  passes, fails with another error or is planned no more; dismissing it by hand changes nothing in the hold, as
  [An action on hold](Tick-and-scheduler.md#an-action-on-hold) says.
- `inbox retry` records the request in the ledger and runs no tick: the first tick after it applies the action once,
  whatever the hour, and a tick asleep is woken. It exits 1, naming why, on an id that names no signal, on a signal of
  another kind and on one whose action is on hold no more; on a retry already asked for it changes nothing and says so.
- `inbox ratify` ratifies a `new` pattern by its `ACTION`, for the registered project its `TARGET` names: `wave`
  records a request and launches its planner; `constraint` proposes a `CONSTRAINT` of the kind `--kind` names and
  records a request the same way; `order` records an `ORDER` of its `RECIPE`, active. A pattern whose action is
  `dismiss` exits 1 naming `brigade inbox dismiss`; a pattern that is not `new` exits 1 naming its status.
- The evidence of a study's signal is the study, the run and the Markdown rendered from the answer.

</details>
