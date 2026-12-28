Which AI clients brigade runs its agents through, how a client is chosen per machine, project and slot, what each
supported client can do, and the fallbacks brigade puts in place of what it cannot.

## Choosing the client

The `client` key of `config.toml` selects the client adapter:

| `client` | Adapter |
|---|---|
| `claude-code` | Claude Code |
| `vibe` | Mistral Vibe, its Rust CLI |
| `fake` | the adapter that replays recorded result documents |
| `fake-fallback` | the `fake` adapter under another name, the fallback of the tests |
| any name `<name>` | an executable `brigade-client-<name>` on your `PATH` |

The table `[clients.<name>]` of `config.toml` holds the settings of that adapter.

## The models of a client

```toml
[reasoning]
deep = { model = "mistral-large", effort = "high" }
```

Each adapter binds a model to each reasoning level; a row of `[reasoning]` in `config.toml` replaces the model of its
level, whatever the client:

| Adapter | Model of a level no row binds | What the row sets | Settings of `[clients.<name>]` |
|---|---|---|---|
| `claude-code` | `fable` for deepest and deep, `opus` for standard, `sonnet` for light | `--model` and `--effort` | none |
| `vibe` | `mistral-medium-3.5` for every level | `VIBE_ACTIVE_MODEL`; the effort is not translated, Vibe taking none | none: `[clients.vibe]` is read by no key |

The `vibe` adapter runs `vibe` from your `PATH` with `VIBE_CLI=rust`, Vibe's Rust CLI, and reads the usage and the
transcript of a session from Vibe's session store, `.vibe/logs/session/unified` under your home. A session it ends at
its turn cap is relaunched fresh from the progress file: it answers no resume. The Rust CLI reads its credentials from
the keyring over the D-Bus session bus, so a launch passes it `DBUS_SESSION_BUS_ADDRESS` from the environment brigade
runs in; the systemd user manager running the timer carries it, and a launch without it reaches no keyring.

## A client per slot

```toml
[slot_clients]
review = "vibe"
```

The table `[slot_clients]` of `config.toml` binds a slot to another client adapter, one key per slot among the nine.
A slot runs on the client `[slot_clients]` binds to it, else on the `CLIENT` of its project, else on the `client` key.

## A fallback client

```toml
[fallback]
client = "vibe"

[fallback.reasoning]
standard = { model = "devstral", effort = "high" }
light = { model = "devstral-small", effort = "medium" }
```

While a rate limit of a client is in force and none of the fallback, no wave pauses on the quota: the tick launches
the runs of the tasks on the fallback, with the model its table `[fallback.reasoning]` binds to the level of their
role, and a run cut on `rate_limit` continues there at the next tick, in a new session on its progress file. A role
whose level the table does not bind waits for the reset, its task in `blocked:quota`; an order, a study and a report
wait for it too. From the reset, the next launches and the next segment of a run on the fallback go back to the
client; a running segment is never cut. Each switch records `run.client_switched`. A rate limit of the fallback
itself pauses the waves as a rate limit does without one.

## What each client can do

`brigade adapter matrix` prints one row per client adapter and one column per capability: `full` when the probe
declares it, `fallback` when brigade replaces it, `absent` for a launch or a result it cannot do; the legend names
each fallback. For the built-in adapters, `brigade adapter matrix --markdown` prints:

<!-- adapter matrix: begin -->
| Supported client | Launch | Result | Resume | Transcripts | Actions | Recorded-acts | Turn count | Tool grants | Reset hour | Graceful stop |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| claude-code | full | full | full | full | full | full | full | full | full | full |
| vibe | full | full | fallback | full | fallback | full | full | full | fallback | fallback |

| Test-suite adapter | Launch | Result | Resume | Transcripts | Actions | Recorded-acts | Turn count | Tool grants | Reset hour | Graceful stop |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fake | full | full | fallback | fallback | fallback | fallback | fallback | fallback | fallback | fallback |
| fake-fallback | full | full | fallback | fallback | fallback | fallback | fallback | fallback | fallback | fallback |

Fallbacks:

- no resume: a fresh launch from the progress file
- no transcripts: brigade's log of the run
- no actions: one raw record per line of the client's output
- no recorded-acts: a profile of the segment that says nothing was read
- no turn count: turns null and the run held on the clock alone
- no tool grants: the client's unattended mode and a disposable worktree for a reading slot
- no reset hour: now plus thirty minutes
- no graceful stop: the hard cut at the wall-time limit
<!-- adapter matrix: end -->

## Adapter operations

```
brigade adapter <operation> [--json] < request.json    # the configured adapter
brigade-client-<name> <operation> < request.json       # an external adapter
```

`<operation>` is one of `probe`, `launch-argv`, `parse-result`, `resume-argv`, `transcripts`, `actions` and
`recorded-acts`. The request
is a JSON document on stdin, and the answer a JSON document on stdout. The probe answers `models`, the model the
adapter binds to each reasoning level.

> **Watch out:** brigade checks every answer against the shape of its operation and names the adapter, the operation
> and the key of an answer that departs from it.

## Details and edge cases

<details><summary>The outcome of a run, as <code>parse-result</code> answers it</summary>

The `outcome` of a `parse-result` answer is `done`, `handed_over`, `blocked`, `undeclared`, `failed` or `soft_limit`:

| `outcome` | When |
|---|---|
| `done`, `handed_over`, `blocked` | the run declares it on the last line of its final message, `brigade-end: <outcome>`, which the brief of every segment asks for |
| `undeclared` | that line is missing or names another value |
| `failed` | an error of the client |
| `soft_limit` | the client ended the session itself once the `stop_at` of its request had passed |

</details>

<details><summary>What <code>recorded-acts</code> answers</summary>

The request holds `output`, the whole output of one segment. The answer holds what the client recorded of it, from
which brigade computes the [profile of the segment](Ledger.md):

| Key | Meaning |
|---|---|
| `cut` | the record stops before the end of the session |
| `started_at` | the instant the session started, `null` when the client records none |
| `token_weights` | the weight of each kind of token in the cost of a turn, `null` for a client that reports no cost |
| `turns` | for each turn, the instants of its messages, whether it finished the session, and its tokens |
| `acts` | for each tool call and each message of text alone: its turn, its shape, its command or its target, the instants it was issued and answered, and its result |

- The shape of an act is `shell`, `read`, `search`, `edit`, `wait`, `text` or `other`: the adapter translates the
  names of the tools of its client, and brigade names none.
- `claude-code` reads its answer in the stream of the segment. `vibe` reads it in the journal of the session, under
  `~/.vibe/logs/session/unified/`, that the first line of its output names.
- An adapter that does not answer it gives a profile that says nothing was read.

</details>

<details><summary>How the commands report a slot bound to another client</summary>

- `brigade role list`, `brigade doctor` and `brigade adapter <operation>` answer for the `client` key, and name every
  slot the table binds to another client: `slot <slot> runs on <client>`.
- `brigade role list` and `brigade adapter` state that key as `answers for <client>`; `brigade adapter` writes it on
  stderr, its stdout holding the adapter's answer alone.
- `brigade doctor` names it on its `client` line.
- `brigade role list` probes the client of each such slot too, its model column showing the model that client binds,
  and exits 1 naming an adapter it finds nowhere.

</details>

<details><summary>More on <code>brigade adapter matrix</code></summary>

- Its rows cover every client adapter, built-in or `brigade-client-<name>` on your `PATH`; its columns are read from
  the probe with the settings of `config.toml`.
- Every row carries its audience: a supported client, or an adapter of the test suite, the modules of
  `brigade/adapters/test_clients/`.
- An adapter whose probe fails gets a row naming the error, and the command exits 1.
- `--json` prints the document; `--markdown` the two tables above, which are its output for the built-in adapters. A
  test of `tests/guards/` fails when they drift.

</details>

<details><summary>Settings of the <code>fake</code> adapter</summary>

The fake reads these keys of `[clients.fake]`:

| Key | What it does |
|---|---|
| `recordings` | the directory whose `<role>.json` it replays, or `<role>.resumed.json` when that file exists and its brief opens on the `Progress so far` section |
| `features` | the comma-separated features its probe declares: `turn_count`, `tool_grants`, `reset_hour`, `graceful_stop`; none by default |
| `hold` | for tests of the clock and of the handover: a file whose presence it waits out before answering |
| `progress` | for those tests: a text it appends as it is to the progress file of the run, in either form |
| `interval` | for those tests: the seconds it waits after each line of its recording |
| `operations` | comma-separated, adds operations to its probe: with `actions`, a line of its recording that is a result document is a result and any other line a text; with `transcripts`, it answers the document `<session_id>.transcripts.json` of `recordings` |

</details>
