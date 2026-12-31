How a git repository becomes a project brigade works on with `brigade project add`, what it discovers, where the
project declares its commands, and how a project is listed, shown, paused and resumed.

## Commands

```
brigade project add <path> [--name N] [--force] [--yes] [--init-corpus] [--corpus-mode control|area] [--corpus FOLDER]
brigade project list
brigade project show <name>
brigade project pause <name>     # pause and resume set the status of a project
brigade project resume <name>
```

Every command prints text or, with `--json`, a JSON document.

## What `project add` discovers

A project is a `PROJECT` entity of `projects.awawa` in the registry, the registry. `project add` registers
a git repository under the basename of its path, every character outside letters, digits and `_` turned into `_`, or
under `--name`.

| What | Read from |
|---|---|
| the absolute path | the path given |
| the `owner/name` | the `origin` remote |
| the main branch | `origin/HEAD`, else the branch checked out |
| the corpus folder | the folder holding the tracked `.awawa` files |
| the forge | `github` for a remote on github.com |

`project add` records no command of the project: its commands are its recipes, below.

## The commands of a project

A project declares its commands as three recipes of its own, each a list of `command` steps whose `ARGV` lines
are one argv, run without a shell:

| Recipe | What brigade does with its steps |
|---|---|
| `setup` | runs them in each new task worktree, stopping at the first that fails |
| `acceptance` | `brigade build check`, the preflight and the tick's commit checks run each, whatever the others returned |
| `heavy` | never runs them: `brigade build context` prints each as its argv joined, left to continuous integration |

A recipe is a `RECIPE` entity of the project's corpus, or a TOML file of `.brigade/recipes/` for a project without
corpus; brigade reads it in the worktree it checks or sets up, so a branch that changes a recipe is checked under
it. A project without one of the three recipes has no command of it.

```
RECIPE acceptance
	SCHEMA_VERSION 1
	MAX_WALL 10
	STEP command
		ARGV "python3"
		ARGV "-m"
		ARGV "unittest"
```

> **Watch out:** every command exits 1 naming `brigade init` until the registry exists, and needs awawa on
> `PATH`.

> **Watch out:** a path or a name already registered is refused unless `--force` rewrites it.

`brigade project add <path> --force` on a project already registered:

| Fields of the `PROJECT` entity | What `--force` does |
|---|---|
| `PATH`, `REMOTE`, `MAIN`, `CORPUS`, `MODE`, `FORGE` | rewrites them from what it discovers or is told |
| the settings: every other field but `STATUS`, such as `SLOTS`, `MERGE`, `PRIVATE`, `PUBLIC` or `DESC` | keeps them as written, in their order, unless the answer below removes one |
| `STATUS` | leaves it as written: a paused project stays paused until `brigade project resume` |

On a terminal, and before it writes anything, it lists the settings held, numbered from 1, one entry per value, and
asks one question of three answers:

- `keep all`, the default, which an empty answer takes;
- `select`, which then asks the numbers to keep, separated by commas, as `1,3`: the other entries are removed;
- `discard all`, which removes every setting with no second question.

Any other answer, or a number out of the list, exits 2 and leaves the registry untouched. A project holding no setting
is asked nothing. With `--yes`, or with stdin not a terminal, every setting is kept and nothing is asked: `--yes`
silences the questions on the corpus below too, as a missing terminal does. The command prints every field as written,
then each entry removed.

A project found at its path under another name is rewritten under the name given, unless another entity of the
registry, such as its `POLICY`, still names the old one: the change is then refused and the registry restored.

## The check runs that count

On a project of `FORGE github`, only the check runs of the checks the forge requires count: a required check passes
on `success`, `neutral` or `skipped`, and an optional one, whatever it concluded, turns no head red, holds no merge,
no rebase and no verification, and launches no repair.

The checks a branch requires are read on GitHub from the rules of the branch and from its older branch protection,
added together. A branch neither of them requires a check on, a milestone branch or a task branch, is read with the
list of the `MAIN` of the project. A private repository of a free plan, on which GitHub holds no rules, is read as
requiring what its older protection says, none as a rule.

A commit status, which an external service posts on a commit without a check run, is read as a check run of its name:
`success` passes, `failure` and `error` fail, `pending` is waited for, and one GitHub still expects has not run.

Where the forge requires no check on `MAIN` either, `COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED` of the `PROJECT` decides:

| Value | What counts |
|---|---|
| `true`, the default | every check run counts as a required one, but those that concluded `neutral` or `skipped`, left out; a head whose check runs are all left out is proven as a head with no check run |
| `false` | none: every check run is optional, and a head is proven by the checks brigade runs locally |

With `true`, written or by default, each tick that reads the project writes one warning in its log, and
`brigade doctor` prints one: `MAIN` requires no check, so every check run counts. Two ways out: set the required
checks of `MAIN` on the forge, or set `COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false` on the project.

> **Watch out:** a job that can conclude `neutral` or `skipped` is not to be among the checks required on GitHub,
> except one its workflow skips after finding that the pull request holds nothing for it to check.

## A repository that already holds a corpus

A repository tracking a `.awawa` file is registered in one of two corpus modes, the `MODE` field of its `PROJECT`
entity, `control` when absent.

| `--corpus-mode` | How brigade uses the corpus |
|---|---|
| `control` | it writes its milestones and tasks in the corpus of the project, whose folder is the common path of the tracked `.awawa` files |
| `area` | it keeps to a folder of its own, `brigade/` at the root by default, holding its own schema and read as the awawa workspace: the corpus of the project is never read |

Without the option, `project add` asks on a terminal, then proposes the folder to confirm, `--corpus` overriding it;
with stdin not a terminal, it exits 2 naming `--corpus-mode`. `area` refuses a folder holding a corpus that is not
brigade's own, its schema lacking the types of the template, declaring another, or leaving the `IMPL` of a task an
anchor; a schema an earlier brigade installed is brigade's own. It installs the template on a branch and pull request
or merge command, as `--init-corpus` does.

> **Watch out:** in `area` the schema of the folder declares `IMPL` a string, an awawa anchor resolving only inside its
> workspace, so the lint does not check the anchors: the promotion check at the preflight, which resolves each `IMPL`
> from the root of the repository, is their only check, and `project add` says so on stderr.

A project whose `MODE` is `none` is refused by every command that reads its corpus, exit 1 naming the mode, and the tick
skips it on stderr.

> **Watch out:** a machine installed before `MODE` keeps a schema that refuses `area`, which `brigade doctor` reports
> as differing from the shipped one, until `brigade init` upgrades it.

## A corpus for a project that has none

`brigade plan` and the tick read the awawa corpus of a project. `--init-corpus` gives one to a repository that tracks
no `.awawa` file: it commits the schema brigade reads as `_schema.awawa` of the folder `--corpus` names, `corpus/` by
default, on the branch `brigade/init-corpus` cut from the main branch, and registers the project with that folder. The
checkout of the project is left as it is.

| The forge of the project | What delivers the branch |
|---|---|
| `github` | a pull request into the main branch, whose number is printed |
| `none` | the branch stays local and the command prints `git -C <path> merge brigade/init-corpus` |

Once the branch is merged, `brigade plan context` and `brigade plan record` accept the project.

> **Watch out:** the schema `--init-corpus` commits is the project's from then on: no command upgrades it. A corpus
> given its schema before the field `REFERENCE` of TASK keeps a schema without it, and its planner reports a reference
> as a question. Copy the block `FIELD REFERENCE`, with `COVERS`, `REVISES` and `READ` nested under it, from `brigade/corpus/data/project_schema.awawa.tpl`
> under `SCHEMA TASK` of its `_schema.awawa`, in a pull request of the project.

> **Watch out:** a repository already tracking a `.awawa` file exits 1 naming it, and so does a branch
> `brigade/init-corpus` that already exists.

<details><summary>How a write reaches the registry</summary>

Every write:

1. takes the lock of the corpus repository in `$XDG_STATE_HOME/brigade/locks/`;
2. runs `awawa fmt` on `projects.awawa` and `awawa lint --strict` on the corpus;
3. commits.

A failing lint restores the file and exits 1.

</details>
