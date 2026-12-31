Every command of brigade, what it does in one line, and the page that documents it. The lines come from
`brigade --help` and `brigade <command> --help`, with the departures listed at the end of the page.

- Every command accepts `--json`, which prints the output as a JSON document, and `--verbose`, which prints every
  subprocess the command runs on stderr ([Trails](Trails.md)).
- `brigade --version` prints the version of brigade.
- A command this page does not list is a task of the corpus, not delivered yet.

## Setting up

| Command | What it does | Page |
|---|---|---|
| `brigade doctor` | inspect the prerequisites and report the optional items with their fallback | [Install](Install.md) |
| `brigade init [--remote <url>]` | create the registry repository, its schema and `config.toml`; `--remote` sets the url as its `origin` | [Install](Install.md) |
| `brigade project add\|list\|show\|pause\|resume` | register the projects brigade works on, list and show them | [Projects](Projects.md) |
| `brigade adapter <operation>` | answer one operation of the configured client adapter: `probe`, `launch-argv`, `parse-result`, `resume-argv`, `transcripts`, `actions`, `recorded-acts` | [Client adapters](Client-adapters.md) |
| `brigade adapter matrix` | print the capabilities every client adapter declares | [Client adapters](Client-adapters.md) |
| `brigade role list\|show\|lint` | list, show and lint the roles each slot resolves to | [Roles](Roles.md) |
| `brigade tool add <name> [<path>]` | register the program a name stands for, found before the PATH; without a path, the one the PATH of the terminal finds | [Install](Install.md) |
| `brigade tool list` | list the registered tools, each with whether its path is found and the PATH entry it overrides | [Install](Install.md) |
| `brigade tool remove <name>` | remove a registered tool, its name found on the PATH again | [Install](Install.md) |
| `brigade scheduler install\|status\|wake` | install what fires the tick, report it, and wake it | [Tick and scheduler](Tick-and-scheduler.md) |

## Running work

| Command | What it does | Page |
|---|---|---|
| `brigade request new\|show\|list\|cancel` | record the requests of the projects, list, show and cancel them | [Waves](Waves.md) |
| `brigade request replan` | relaunch the planner of a planning request whose planner run is no longer live | [Waves](Waves.md) |
| `brigade plan record` | record the plan of a request, one `MILESTONE` and its tasks, on `plan/<request>` and deliver it to the main branch | [Waves](Waves.md) |
| `brigade plan context` | print the context a planner reads to plan a request | — |
| `brigade wave start\|show\|list\|cancel\|resume\|requeue` | start the waves of the projects, list, show and cancel them | [Waves](Waves.md) |
| `brigade build context\|check\|push\|pr\|promote` | work on a task of a wave from its worktree | [Tasks](Tasks.md) |
| `brigade build capture <task>` | capture each page the `REFERENCE` of a task covers, delivered and reference, as PNG files | [Review](Review.md) |
| `brigade page <page>` | print one page of the dashboard as a standalone HTML document, the delivered page of brigade's recipe `capture` | [Review](Review.md) |
| `brigade review context\|verdict` | print what the review of the pull request of a task judges, and record its verdict | [Review](Review.md) |
| `brigade remediate context\|reply` | answer the review of the pull request of a task | [Review answers](Review-answers.md) |
| `brigade rebase context\|done\|pr` | put the pull request of a task back on its base, or open the pull request repairing a red main branch | [Rebase on the base](Rebase-on-the-base.md) |
| `brigade run start <procedure>` | run a procedure as a slot through the client adapter | [Runs](Runs.md) |
| `brigade run list\|show\|note\|stop\|prune\|stop-hook` | list the runs, show one, hand one a note for its next segment, stop one and prune them; the hook a client calls past the soft limit of its run | [Runs](Runs.md) |
| `brigade tick --once\|--dry-run\|--loop` | decide and apply what the facts call for, once or in a loop | [Tick and scheduler](Tick-and-scheduler.md) |
| `brigade study new\|run\|context\|answer\|list\|show\|pause\|resume` | record the studies, run them, print their context and take their answers | [Studies](Studies.md) |
| `brigade collector run <name>` | run a collector and print the summary and the path of its collection; `key=value` pairs are its parameters | [Studies](Studies.md) |
| `brigade collector list` | list every collector found, its name and its source | [Studies](Studies.md) |
| `brigade preflight <name>` | run the collectors and the checks of a named preflight; `key=value` pairs are their parameters | [Preflight](Preflight.md) |
| `brigade preflight review-pull-request pr=<pr>` | run the deterministic checks of the pull request of a task before any judgment, the size included | [Preflight](Preflight.md) |
| `brigade preflight add <name> <step>` | add a collector or a check, `key=value` pairs its parameters, to a custom preflight of the project, committing nothing | [Preflight](Preflight.md) |
| `brigade check list` | list every check found, its name and its source | [Preflight](Preflight.md) |
| `brigade recipe list` | list every recipe found, its name and its source — project, machine, built-in, `wave` native — in the order they resolve | [Recipes](Recipes.md) |
| `brigade recipe show <name>` | print the recipe named, as it resolves, and its source | [Recipes](Recipes.md) |
| `brigade recipe lint <name>` | check a recipe against its schema, its names and its params; refuse a client or model key and a command running the client's binary | [Recipes](Recipes.md) |
| `brigade order new <recipe> [--project] [--every] [key=value...] [text]` | record an ORDER of the recipe, named after the recipe and the instant, and run it once unless `--every` gives it a schedule; `key=value` is a param the recipe declares, any other word the text, one at most | [Recipes](Recipes.md) |
| `brigade order run <order>` | run the steps of the recipe of an order, each result a file under `runs/<id>/steps/`; a parked order resumes at its first undone step; a name no `ORDER` defines runs as a study | [Recipes](Recipes.md) |
| `brigade order context <run>` | print the documents of a run of an order and the schema of the answer its judge step writes | [Recipes](Recipes.md) |
| `brigade order answer <run> --file <file>` | validate the answer of the judge step of a run of an order against the schema it names and record it | [Recipes](Recipes.md) |
| `brigade order list` | list every order with its recipe, its project, its schedule and its status | [Recipes](Recipes.md) |
| `brigade order show <order>` | print one order with each of its runs and their outcome | [Recipes](Recipes.md) |
| `brigade order pause <order>` | set an order paused: the tick no longer runs it | [Recipes](Recipes.md) |
| `brigade order resume <order>` | set a paused order active again | [Recipes](Recipes.md) |
| `brigade order cancel <order>` | set an order archived: it is never due again | [Recipes](Recipes.md) |

## Observing

| Command | What it does | Page |
|---|---|---|
| `brigade status` | print the Home document: the projects, the open waves, the inbox and the scans holding new signals, the quota, the last tick, the tasks it did not launch, the studies, the parked orders, the last wave closed and the last milestone reported | — |
| `brigade note <text>` | record a note in the inbox | [Inbox](Inbox.md) |
| `brigade inbox list\|show\|dismiss` | list, show, dismiss and retry the signals of the inbox and show its study answers | [Inbox](Inbox.md) |
| `brigade inbox ratify` | ratify a pattern by its action | [Inbox](Inbox.md) |
| `brigade inbox retry <id>` | ask for the retry at the next tick of the action on hold a signal tells | [Inbox](Inbox.md) |
| `brigade notice dismiss <notice>` | dismiss the notice of the waves a tick resumed by itself, which Home and `brigade status` show | [Tick and scheduler](Tick-and-scheduler.md) |
| `brigade report list\|show` | print one row per report, of a milestone, of a task or of a wave, and per order result, or one of them rendered from its entity | — |
| `brigade ledger [budgets\|compare]` | read the event ledger: an overview, a task or a project | [Ledger](Ledger.md) |
| `brigade process list\|show` | list the subprocesses brigade started and show those of one run, tick or command | [Trails](Trails.md) |
| `brigade corpus <project>` | read a registered project's tree at a branch, a SHA or a worktree; `-- <awawa args>` runs awawa there | [Project tree at a ref](Project-tree-at-a-ref.md) |
| `brigade serve` | serve the dashboard on the loopback address until SIGINT or SIGTERM | [Dashboard](Dashboard.md) |
| `brigade awawa-addon` | answer the documents of the awawa tab over standard input and output, one JSON line each; brigade serve starts it | [Dashboard](Dashboard.md) |

<details><summary>Lines that depart from the help</summary>

- `brigade adapter <operation>`: the line names the six operations in place of the help line of `brigade adapter`,
  which covers `matrix` too.
- `brigade review context|verdict` and `brigade report list|show`: each line joins the help lines of its two
  subcommands, `review context` and `review verdict`, `report list` and `report show`.
- `brigade report`: `brigade --help` prints an empty line for it; its line comes from its two subcommands.

</details>
