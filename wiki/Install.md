How to install brigade, check the machine with `brigade doctor`, and create the registry and `config.toml`
with `brigade init`.

brigade needs Python 3.11.4 or later and nothing outside its standard library.

## Install

From a clone, link the entry point into a directory on your `PATH`; brigade then runs from any working directory:

```
git clone https://github.com/delairec/brigade.git
mkdir -p ~/.local/bin
ln -s "$PWD/brigade/bin/brigade" ~/.local/bin/brigade
brigade --version
```

Or build the single-file zipapp, which needs `python3` alone, and run or copy `dist/brigade.pyz`:

```
python3 build.py
python3 dist/brigade.pyz --version
```

> **Watch out:** below Python 3.11.4, brigade exits non-zero and names the version it needs and the version it found.

## Check the machine: `brigade doctor`

```
brigade doctor          # exit 1 when a required item is missing
brigade doctor --json
```

`brigade doctor` tells whether brigade can run on the machine. A missing required item is a finding and the exit code
is 1; a missing optional item is a warning, reported with its fallback.

| Item | Required |
|---|---|
| Python 3.11.4 or later | yes |
| git | yes |
| awawa 2.7 or later | yes |
| the probe of the client adapter `config.toml` names | yes |
| a user systemd instance | no |
| the linger of the user, read from `loginctl show-user <user> --property=Linger` for the user of the run where the scheduler is `systemd` as `scheduler install` chooses it: without it the timer stops at logout | no |
| gh and the account it is logged in as | no |
| awawa-web | no |
| the instructions corpus `config.toml` names, `awawa lint --strict` clean or not | no |
| the path of each registered tool, `brigade tool add` having named it; the line says which PATH entry it overrides | yes |
| an installed `_schema.awawa` identical to the shipped one | no |

`brigade build capture`, and `brigade review context` on a task citing a `REFERENCE`, run `firefox --headless`: Firefox
is needed on the machine of the tick for those captures only. `brigade doctor` names a registered project that declares
a recipe `capture` while `firefox` is not on `PATH`.

An installed `_schema.awawa` that differs from the shipped one is a warning naming `brigade init`, which upgrades it:
it writes the shipped schema in its place, every entity of the registry kept as it is, and checks the registry with
`awawa lint --strict`. When lint passes, it commits `_schema.awawa` alone and reports the schema `upgraded`; when lint
refuses an entity the shipped schema no longer admits, it puts the installed schema back, commits nothing and exits 1
with the output of lint: correct the entities lint names, then run `brigade init` again.

<details><summary>Rarer warnings of <code>brigade doctor</code></summary>

- A `POLICY` that sets `REVIEW approval` (`verdict` by default) is a warning naming its project while the `build` and
  `review` slots of `[forge_accounts]` are not bound to two distinct logins: GitHub refuses an approval by the author
  of a pull request.
- A project of `FORGE github` whose main branch requires no check on the forge is a warning while every check run
  counts: [The check runs that count](Projects.md#the-check-runs-that-count) gives the two ways out.
- A `config.toml` that is not TOML is reported with the error of its one read on every line that needs it: the client,
  gh, its logins, the review mode and the instructions corpus. gh is not run.

</details>

## Register a tool: `brigade tool add`

```
brigade tool add node                        # the node the PATH of this terminal finds
brigade tool add node /opt/node/bin/node     # this one
brigade tool list                            # each tool, its path, whether it is found, the PATH entry it overrides
brigade tool remove node                     # node is found on the PATH again
```

Register a tool when the tick must find the one your terminal finds. The tick runs with the `PATH` it was installed
with, `brigade scheduler install`: a program a version manager puts on the `PATH` of a terminal alone, `node` for one,
is missing there, or is another version, and the checks of a project fail on it.

- The three commands write the table `[tools]` of `config.toml`, one line per name, every other byte of the file kept.
  You may edit it by hand as well: `node = "/opt/node/bin/node"`.
- `add` refuses a path that is no executable file and a name the `PATH` finds nowhere; `remove` refuses a name that is
  not registered. Each refusal leaves the file as it was.
- A registered name is found before the `PATH` by brigade, by each process it starts, by the programs those start and
  in the shell of an agent, whose brief names each registered tool.
- It takes the place of the `PATH` alone: a plugin of a project or of the machine under the same name is still found
  before it.
- A registered path gone falls back on the `PATH`. The tick then registers the tool again by itself or asks you, as
  [Tick and scheduler](Tick-and-scheduler.md) says.

> **Watch out:** a newer version installed beside a path that still exists is not picked up: the path registered is the
> one that runs, until you run `brigade tool add` again.

<details><summary>How a registered tool is found first</summary>

- Each command of brigade links the registered tools in `$XDG_STATE_HOME/brigade/tools/` and puts that directory first
  on the `PATH` it hands to each process. A link whose path is gone is skipped, as any program does, which leaves the
  `PATH`.
- A login shell reads its start files, which may put a directory ahead of it. Vibe runs each command in one: brigade
  hands it `$XDG_STATE_HOME/brigade/shells/`, which holds `zsh`, `bash` and `sh`, each running the shell of the same
  name, the registered one before that of the `PATH`, with the registered tools first again. Each command of brigade
  removes from it a shell found nowhere any more.
- A command that sets its own `PATH`, or an interactive shell an agent opens, follows what it sets.

</details>

## Create the registry: `brigade init`

```
brigade init
brigade init --remote <url>
brigade init --json
```

It creates the registry in `$XDG_CONFIG_HOME/brigade/`, `~/.config/brigade/` by default:

- a git repository holding `_schema.awawa` and a `.gitignore`, committed with your git identity;
- `config.toml`, the machine configuration, every key commented out and never committed.

With `--remote <url>`, the url is set as the remote `origin` of the registry repository. Run again with the same url,
it leaves it as it is; a registry whose `origin` is another url exits 1, naming the `git remote set-url` that changes
it.

> **Watch out:** `brigade init` needs `user.name` and `user.email` set in git.

<details><summary>Running <code>brigade init</code> again</summary>

Run again, it upgrades a `_schema.awawa` that differs from the shipped one, as above, and leaves one identical to it
`present`. `config.toml` and `.gitignore` are left as they are: one that differs from the shipped file is reported as
a warning.

</details>
