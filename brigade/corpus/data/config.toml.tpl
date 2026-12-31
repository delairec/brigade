# brigade's machine configuration: read on this machine only, never committed.
# Every key is commented out, and brigade uses its own default for each.
# brigade keeps its state in $state_root and its caches in $cache_root.

# The client adapter that runs the agents: a built-in adapter, or an executable brigade-client-<name> on PATH.
$client_line

# What fires the tick: systemd, cron or loop.
# scheduler = "systemd"

# The attempts at reading the token of a login of [forge_accounts], 1 or more, the delay doubling from one second;
# the attempts exhausted, the command stops and no other account is used in its place.
# forge_attempts = 3

# The form of the progress of a run: awawa, a corpus of ENTRY and HANDOVER entities, or markdown.
# document = "awawa"

# The root of an instructions corpus the roles are read from.
# instructions = ""

# The directory the tick cuts the worktree of each task under, absolute or relative to the repository of the project;
# by default .brigade/worktrees of the repository, which the tick adds to the .gitignore of the wave's branch.
# worktree_root = ""

# The link the dashboard opens a file with, {path} and {line} replaced.
# ide_link = ""

# The port brigade serve listens on, on the loopback address 127.0.0.1 alone, from 1 to 65535.
# dashboard_port = 8470

# The bound, in MB, of the cache of the trees brigade corpus extracts; the least recently read are removed past it.
# refs_cache_mb = 1024

# The seconds a run is given per turn of its budget: the wall-time limit of a run is ceil(budget × 1.25) × seconds_per_turn.
# seconds_per_turn = 30

# The seconds before the wall-time limit of a segment at which a client that supports it stops between two turns,
# a positive number; a wall-time limit not above it gives no such stop.
# soft_limit_margin_s = 120

# The days a trail of ticks/ and processes/ is kept in $state_root, 1 or more; older trails are removed at each tick and command.
# trail_days = 7

# The finished and dead runs kept in $state_root/runs, 1 or more; past it, each run removes the oldest at its end,
# a running run and a run a resume after a rate limit takes up spared and not counted.
# runs_kept = 100

# The judging runs of studies the tick lets live at once on this machine, 1 or more; a scan launches no run and counts in
# no cap, and the tick never launches a study while a run of it is live.
# study_runs = 2

# The minutes past which brigade scheduler status reports the last tick as stale and exits 1, 1 or more.
# tick_stale_after = 15

# The minutes past which the tick records a stall in the inbox for a task of an open wave it has taken no action on,
# 1 or more: no live run, neither merged nor parked nor blocked on the quota.
# stall_after = 60

# The hours of the reset window of the client's quota, 1 or more: brigade status sums the usage of the runs finished
# within it.
# quota_window_hours = 5

# The seconds between two reads of a running segment's output into the log of its run, a positive number.
# log_poll_s = 2

# The model and effort a reasoning level maps to, replacing that row of the client adapter's table;
# levels deepest, deep, standard, light.
# [reasoning.deep]
# model = ""
# effort = ""

# The settings of a client adapter, one table per adapter, each value a string the adapter reads;
# the fake adapter replays the recorded result documents of its recordings directory.
# [clients.fake]
# recordings = ""

# The role a slot runs, read from an AGENT entity of the instructions corpus, one key per slot bound;
# slots plan, build, review, remediate, rebase, report, triage, rules, explore.
# [slots]
# plan = ""

# The procedure the tick launches for a slot in place of the one brigade ships, a name or a path resolved as the
# argument of brigade run start is; key build, in place of build-task.
# [procedures]
# build = ""

# The client adapter a slot runs on, in place of the CLIENT of the project and of the client key, one key per slot
# bound; slots plan, build, review, remediate, rebase, report, triage, rules, explore.
# [slot_clients]
# review = ""

# The gh login a slot acts as, or the key cli for the gh calls brigade makes itself: a process of a bound key
# carries the token gh auth token --user <login> prints, an unbound one acts as gh's active account;
# keys plan, build, review, remediate, rebase, report, triage, rules, explore and cli.
# [forge_accounts]
# cli = ""

# The program a name stands for, found before the PATH by brigade, by each process it starts and in the shell of an
# agent; brigade tool add, list and remove write it. A path gone falls back on the PATH.
# [tools]
# node = "/opt/node/bin/node"
