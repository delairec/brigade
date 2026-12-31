import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.cli.read_ledger_events import read_ledger_events
from tests.cli.recipe_schema import RECIPE_SCHEMA
from tests.cli.run_test_case import COUNTING_CLIENT, DONE_RESULT, FILE_POLL_S, FILE_WAIT_S
from tests.cli.temporary_machine import CLONE_ENTRY_POINT, REPOSITORY_ROOT, TemporaryMachine
from tests.cli.temporary_project import TemporaryProject
from tests.cli.test_collector_run import install_executable

FORGE = REPOSITORY_ROOT / "tests" / "cli" / "fixtures" / "executables" / "github-over-a-bare-remote"
REMOTE_URL = "https://github.com/sandbox/shop.git"
REHEARSAL_WAIT_S = 120
AUTOMATIC_PLAN_REVIEW_POLICY = "POLICY shop_policy\n\tPROJECT @PROJECT.shop\n\tPLAN_REVIEW auto\n"
SANDBOX_SCHEMA = (
    "SCHEMA TASK\n"
    '\tDESC "a change delivered by one pull request"\n'
    "\tFIELD TITLE string\n\t\tREQUIRED\n"
    "\tFIELD STATUS todo|implemented\n\t\tREQUIRED\n"
    "\tFIELD TYPE feat|fix|test|docs\n\t\tREQUIRED\n"
    "\tFIELD MILESTONE @MILESTONE\n"
    "\tFIELD AFTER @TASK\n\t\tREPEATABLE\n"
    "\tFIELD DELIVERED_BY uint\n"
    "\n"
    "SCHEMA MILESTONE\n"
    '\tDESC "the tasks planned for one request"\n'
    "\tFIELD TITLE string\n\t\tREQUIRED\n"
    "\tFIELD STATUS planned|active|reached\n\t\tREQUIRED\n"
    f"{RECIPE_SCHEMA}"
)
SANDBOX_RECIPES = 'RECIPE acceptance\n\tSCHEMA_VERSION 1\n\tMAX_WALL 10\n\tSTEP command\n\t\tARGV "true"\n'
SANDBOX_TASKS = 'TASK S0\n\tTITLE "Show the cart"\n\tSTATUS implemented\n\tTYPE feat\n'
PLAN = (
    'MILESTONE M1\n\tTITLE "Empty cart"\n\tSTATUS active\n\n'
    'TASK S1\n\tTITLE "Empty the cart in one click"\n\tSTATUS todo\n\tTYPE feat\n\tMILESTONE @MILESTONE.M1\n\n'
    'TASK S2\n\tTITLE "Confirm before emptying the cart"\n\tSTATUS todo\n\tTYPE feat\n\tMILESTONE @MILESTONE.M1\n'
    "\tAFTER @TASK.S1\n\n"
    'TASK S3\n\tTITLE "Count the emptied carts"\n\tSTATUS todo\n\tTYPE feat\n\tMILESTONE @MILESTONE.M1\n'
)
READ_THE_BRIEF = '#!/bin/sh\nbrief=$(cat)\nread_argument() { printf \'%s\\n\' "$brief" | sed -n "s/^$1=//p"; }\n'
RELEASE_FILE = "released"
AWAIT_THE_RELEASE = f'until [ -e "$BRIGADE_RUN_DIR/{RELEASE_FILE}" ]; do sleep 0.1; done\n'
PLANNER_PLAY = (
    READ_THE_BRIEF + 'plan="$BRIGADE_RUN_DIR/plan.awawa"\n'
    f"cat > \"$plan\" <<'PLAN'\n{PLAN}PLAN\n"
    'brigade plan record "$(read_argument request)" --file "$plan" >&2\n'
    'cat -- "$1"\n'
)
BUILDER_PLAY = (
    READ_THE_BRIEF + AWAIT_THE_RELEASE + 'task=$(read_argument task | sed "s/^@TASK\\.//")\n'
    'printf \'%s\\n\' "$task" > "delivered-$task.txt"\n'
    'git add -- "delivered-$task.txt" && git commit --quiet -m "feat: deliver $task" >&2\n'
    'brigade build check >&2 && brigade build pr --subject "deliver $task" >&2 && brigade build promote >&2\n'
    'cat -- "$1"\n'
)
REVIEWER_PLAY = (
    READ_THE_BRIEF + AWAIT_THE_RELEASE + 'verdict="$BRIGADE_RUN_DIR/verdict.json"\n'
    'printf \'{"head": "%s", "verdict": "pass", "findings": []}\\n\' "$(git rev-parse HEAD)" > "$verdict"\n'
    'brigade review verdict "$(read_argument pr)" --file "$verdict" >&2\n'
    'cat -- "$1"\n'
)
REPORTER_PLAY = (
    READ_THE_BRIEF + 'run=$(read_argument run)\nanswer="$BRIGADE_RUN_DIR/report.awawa"\n'
    f'brigade study context "$run" --json | "{sys.executable}" -c '
    '\'import json, sys; print(json.load(sys.stdin)["answer"].rstrip())\' > "$answer"\n'
    'printf \'\\tNARRATIVE "the customer empties the cart in one click"\\n\' >> "$answer"\n'
    'brigade study answer "$run" --file "$answer" >&2\n'
    'cat -- "$1"\n'
)
FORGE_ACCOUNTS = (
    '[forge_accounts]\ncli = "octo-cli"\nplan = "octo-plan"\nbuild = "octo-build"\nreview = "octo-review"\n'
)


class ClassCleanupRegistrar:
    def __init__(self, test_class: type[unittest.TestCase]):
        self.test_class = test_class

    def addCleanup(self, function, /, *arguments) -> None:
        self.test_class.addClassCleanup(function, *arguments)

    def fail(self, message: str) -> None:
        raise self.test_class.failureException(message)

    def id(self) -> str:
        return f"{self.test_class.__module__}.{self.test_class.__qualname__}"


class WaveRehearser:
    def __init__(self, registrar: ClassCleanupRegistrar):
        self.registrar = registrar
        self.root = tempfile.TemporaryDirectory()
        registrar.addCleanup(self.root.cleanup)
        root = Path(self.root.name).resolve()
        self.machine = TemporaryMachine(root)
        self.state = self.machine.state_home / "brigade"
        self.store = root / "forge"
        self.remote = self.store / "remote.git"
        self.tools = root / "tools"
        self.machine.install_awawa(registrar)
        self.install_tools()
        self.machine.run_init()
        self.machine.pause_the_built_in_studies_of_shop()
        self.prepare_sandbox(root / "projects" / "shop")
        self.prepare_client(root / "recordings", root / "plays")
        self.register_sandbox()

    def describe_environment(self) -> dict:
        return {**self.machine.describe_environment(), "PATH": f"{self.tools}{os.pathsep}{self.machine.search_path}"}

    def install_tools(self) -> None:
        install_executable(self.tools / "gh", f'#!/bin/sh\nexec "{sys.executable}" "{FORGE}" "{self.store}" "$@"\n')
        install_executable(self.tools / "brigade", f'#!/bin/sh\nexec "{sys.executable}" "{CLONE_ENTRY_POINT}" "$@"\n')

    def prepare_sandbox(self, path: Path) -> None:
        self.project = TemporaryProject(path, self.machine.describe_environment())
        self.project.run_git("init", "--quiet", "--bare", "--initial-branch=main", str(self.remote))
        self.project.write("corpus/_schema.awawa", SANDBOX_SCHEMA)
        self.project.write("corpus/tasks.awawa", SANDBOX_TASKS)
        self.project.write("corpus/recipes.awawa", SANDBOX_RECIPES)
        self.project.track("corpus")
        self.project.run_git("commit", "--quiet", "-m", "the corpus of the sandbox")
        self.project.run_git("config", f"url.{self.remote}.insteadOf", REMOTE_URL)
        self.project.run_git("remote", "add", "origin", REMOTE_URL)
        self.project.run_git("push", "--quiet", "--set-upstream", "origin", "main")
        self.project.run_git("remote", "set-head", "origin", "main")

    def prepare_client(self, recordings: Path, plays: Path) -> None:
        recordings.mkdir()
        for role in ("planner", "builder", "reviewer", "reporter"):
            (recordings / f"{role}.json").write_text(json.dumps(DONE_RESULT))
        install_executable(plays / "planner", PLANNER_PLAY)
        install_executable(plays / "builder", BUILDER_PLAY)
        install_executable(plays / "reviewer", REVIEWER_PLAY)
        install_executable(plays / "reporter", REPORTER_PLAY)
        self.machine.write_configuration(
            f'client = "fake"\n{FORGE_ACCOUNTS}'
            f'[clients.fake]\nrecordings = "{recordings}"\nplays = "{plays}"\n{COUNTING_CLIENT}'
        )

    def register_sandbox(self) -> None:
        self.run_brigade("project", "add", str(self.project.path), "--corpus-mode", "control")
        projects = self.machine.corpus / "projects.awawa"
        projects.write_text(projects.read_text().replace('\tFORGE "none"\n', '\tFORGE "github"\n\tCHECK_RUNS none\n'))
        self.leave_the_merge_of_the_plan_to_brigade()

    def leave_the_merge_of_the_plan_to_brigade(self) -> None:
        (self.machine.corpus / "policies.awawa").write_text(AUTOMATIC_PLAN_REVIEW_POLICY)

    def run_brigade(self, *arguments: str):
        return self.machine.run_brigade(CLONE_ENTRY_POINT, *arguments, environment=self.describe_environment())

    def read_events(self) -> list:
        return read_ledger_events(self.state / "ledger")

    def is_milestone_reported(self) -> bool:
        events = self.read_events()
        merged = [event for event in events if event["event"] == "task.state" and event["state"] == "merged"]
        reported = [event for event in events if event["event"] == "milestone.reported"]
        return len(merged) == 3 and bool(reported)

    def has_the_report_ended(self) -> bool:
        events = self.read_events()
        [reported] = [event for event in events if event["event"] == "milestone.reported"]
        ended = [event["run"] for event in events if event["event"] in ("order.done", "order.parked")]
        return reported["run"] in ended

    def read_task_states(self, task: str) -> list[str]:
        return [
            event["state"] for event in self.read_events() if event["event"] == "task.state" and event["task"] == task
        ]

    def has_the_wave_closed(self, wave: str) -> bool:
        return any(event["event"] == "wave.closed" and event["wave"] == wave for event in self.read_events())

    def tick_until(self, condition, failure: str) -> None:
        self.list_finished_runs()
        deadline = time.monotonic() + REHEARSAL_WAIT_S
        while not condition():
            if time.monotonic() > deadline:
                self.registrar.fail(f"{failure}: {self.run_brigade('tick', '--dry-run').stdout}")
            completed = self.run_brigade("tick", "--once")
            if completed.returncode != 0:
                self.registrar.fail(completed.stderr)
            self.list_finished_runs()

    def tick_until_the_milestone_is_reported(self) -> None:
        self.tick_until(self.is_milestone_reported, "the milestone was never reported")
        self.wait_until_the_report_has_ended()

    def wait_until_the_report_has_ended(self) -> None:
        self.wait_until(self.has_the_report_ended, "the report of the milestone never ended")

    def read_remote_file(self, branch: str, path: str) -> str:
        return self.project.run_git("--git-dir", str(self.remote), "show", f"{branch}:{path}")

    def read_pull_request(self, number: int) -> dict:
        return json.loads((self.store / "pulls" / f"{number}.json").read_text())

    def list_finished_runs(self) -> list[str]:
        records = sorted((self.state / "runs").glob("*/run.json"), key=self.order_run)
        for record in records:
            (record.parent / RELEASE_FILE).touch()
            self.wait_until((record.parent / "result.json").exists, f"{record.parent} never finished")
        return [record.parent.name for record in records]

    @staticmethod
    def order_run(record: Path) -> tuple[str, str]:
        return json.loads(record.read_text())["task"] or "", record.parent.name

    def wait_until(self, condition, failure: str) -> None:
        deadline = time.monotonic() + FILE_WAIT_S
        while not condition():
            if time.monotonic() > deadline:
                self.registrar.fail(failure)
            time.sleep(FILE_POLL_S)
