import argparse
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from brigade.commands.doctor import COMMAND, doctor
from brigade.corpus.shipped_data import SHIPPED_SCHEMA
from brigade.errors import BrigadeError, CommandFailed, ToolFailure, ToolNotFound
from tests.unit.commands.command_runtime import ProcessAnswer, ScriptedProcessRunner, create_corpus_double
from tests.unit.commands.create_plugin_resolver import ScriptedClient, create_plugin_resolver

GIT_ANSWERS = {
    ("git", "for-each-ref"): ProcessAnswer(stdout="*\tde446f3\torigin/main\n"),
    ("git", "rev-parse"): ProcessAnswer(stdout="8885daa\n"),
    ("git", "rev-list"): ProcessAnswer(stdout="1\t0\n"),
}
CONFIGURATION = (
    'client = "scripted"\ninstructions = "/srv/instructions"\n'
    '[slot_clients]\nreview = "other"\n'
    '[forge_accounts]\ncli = "ada-bot"\nbuild = "ada-bot"\nreview = "rev-bot"\n'
)
PROBE = {
    "schema_version": 1,
    "client": "scripted",
    "version_argv": ["scripted", "--version"],
    "operations": ["probe", "launch", "result"],
    "features": ["turn_count"],
    "models": {},
}
POLICIES = json.dumps({"entities": [{"type": "POLICY", "name": "p1"}, {"type": "POLICY", "name": "p2"}]})
APPROVAL_POLICY = json.dumps(
    {"fields": [{"name": "PROJECT", "atoms": ["@PROJECT.app"]}, {"name": "REVIEW", "atoms": ["approval"]}]}
)
PROJECTS = json.dumps({"entities": [{"type": "PROJECT", "name": "app"}, {"type": "PROJECT", "name": "lib"}]})
PROJECT_ON_GITHUB = json.dumps(
    {
        "fields": [
            {"name": "PATH", "atoms": ["/"]},
            {"name": "MAIN", "atoms": ["main"]},
            {"name": "FORGE", "atoms": ["github"]},
        ]
    }
)
PROJECT_ON_GITHUB_COUNTING_NO_OPTIONAL_CHECK = json.dumps(
    {
        "fields": [
            {"name": "PATH", "atoms": ["/"]},
            {"name": "MAIN", "atoms": ["main"]},
            {"name": "FORGE", "atoms": ["github"]},
            {"name": "COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED", "atoms": ["false"]},
        ]
    }
)
PROJECT_OF_NO_FORGE = json.dumps(
    {
        "fields": [
            {"name": "PATH", "atoms": ["/"]},
            {"name": "MAIN", "atoms": ["main"]},
            {"name": "FORGE", "atoms": ["none"]},
        ]
    }
)
COMMENT_POLICY = json.dumps(
    {"fields": [{"name": "PROJECT", "atoms": ["@PROJECT.lib"]}, {"name": "REVIEW", "atoms": ["comment"]}]}
)
from tests.unit.commands.select_items_named import select_items_named
from tests.unit.create_executable import create_executable
from tests.unit.create_recipe_answers import create_recipe_answers
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime

TOKEN = {"GH_TOKEN": "t0k3n"}
NO_GHOST_ADAPTER = BrigadeError("no client adapter ghost: no built-in module and no brigade-client-ghost on PATH")
EXECUTABLE = 0o755


class ScriptedForgeDouble:
    def __init__(self, environments: dict, account):
        self.environments = environments
        self.account = account
        self.questions = []
        self.required_checks: list[str] | Exception = ["tests"]

    def read_login_environment(self, request: dict, runtime) -> dict:
        self.questions.append(("read_login_environment", request["login"]))
        environment = self.environments[request["login"]]
        if isinstance(environment, Exception):
            raise environment
        return {"schema_version": 1, "environment": environment}

    def describe_account(self, request: dict, runtime) -> dict:
        self.questions.append(("describe_account",))
        if isinstance(self.account, Exception):
            raise self.account
        return {"schema_version": 1, "login": self.account}

    def list_required_checks(self, request: dict, runtime) -> dict:
        if isinstance(self.required_checks, Exception):
            raise self.required_checks
        return {"schema_version": 1, "checks": self.required_checks}


def _create_doctor_answers() -> dict:
    return {
        ("git", "--version"): ProcessAnswer(stdout="git version 2.47.0\n"),
        ("awawa", "--version"): ProcessAnswer(stdout="awawa 2.8.1\n"),
        ("scripted", "--version"): ProcessAnswer(stdout="scripted 1.4.2\nbuild 5\n"),
        ("systemctl",): ProcessAnswer(stdout="running\n"),
        ("loginctl", "show-user", "ada", "--property=Linger"): ProcessAnswer(stdout="Linger=yes\n"),
        ("awawa-web",): ProcessAnswer(),
        ("awawa", "lint"): ProcessAnswer(),
        ("git", "for-each-ref"): ProcessAnswer(),
        ("git", "rev-parse", "--verify", "--quiet", "refs/heads/main"): ProcessAnswer(),
        ("awawa", "status", "POLICY"): ProcessAnswer(stdout=POLICIES),
        ("awawa", "show", "@POLICY.p1"): ProcessAnswer(stdout=APPROVAL_POLICY),
        ("awawa", "show", "@POLICY.p2"): ProcessAnswer(stdout=COMMENT_POLICY),
        ("awawa", "status", "PROJECT"): ProcessAnswer(stdout=PROJECTS),
        ("awawa", "show", "@PROJECT.app"): ProcessAnswer(stdout=PROJECT_ON_GITHUB),
        ("awawa", "show", "@PROJECT.lib"): ProcessAnswer(stdout=PROJECT_OF_NO_FORGE),
    }


SETUP_RECIPE_WITH_AN_EMPTY_ARGV = """schema_version = 1
name = "setup"
description = "the setup of the project"
params = []
max_wall = 30

[[steps]]
kind = "command"
argv = []
"""
SETUP_RECIPE_WITH_A_GATE_STEP = """schema_version = 1
name = "setup"
description = "the setup of the project"
params = []
max_wall = 30

[[steps]]
kind = "gate"
preflight = "ancestry"
"""


class DoctorTestCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.answers = _create_doctor_answers()
        self.probe = dict(PROBE)
        self.forge = ScriptedForgeDouble({"ada-bot": TOKEN, "rev-bot": TOKEN}, "ada-bot")
        self.entities = {}
        plugins = {
            ("client", "scripted"): ScriptedClient({"probe": self.probe}),
            ("client", "other"): ScriptedClient({}),
            ("client", "ghost"): NO_GHOST_ADAPTER,
            ("forge", "github"): self.forge,
        }
        self.runtime = create_test_runtime(
            create_test_paths(Path(self.root.name)),
            run_process=ScriptedProcessRunner(self.answers, fallback=create_corpus_double(self.entities)).run,
            resolve_plugin=create_plugin_resolver(plugins),
        )
        self.runtime.paths.config_root.mkdir(parents=True)
        self.no_option = argparse.Namespace()

    def configure(self, text: str) -> None:
        self.runtime.paths.configuration_file.write_text(text)


class DoctorPrerequisitesTest(DoctorTestCase):
    def test_should_check_git(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ToolNotFound("git"), "finding", "not on PATH"),
            (ProcessAnswer(stdout="git version 2.47.0\n"), "ok", "2.47.0 (no floor)"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["git", "--version"] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {"name": "git", "kind": "prerequisite", "state": state, "detail": detail, "fallback": None},
                    document["items"],
                )

    def test_should_check_awawa_against_its_floor(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ToolNotFound("awawa"), "finding", "not on PATH (floor 2.7)"),
            (ProcessAnswer(stdout="awawa dev\n"), "finding", "dev (floor 2.7)"),
            (ProcessAnswer(stdout="awawa 2.6.0\n"), "finding", "2.6.0 (floor 2.7)"),
            (ProcessAnswer(stdout="awawa 2.8.1\n"), "ok", "2.8.1 (floor 2.7)"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["awawa", "--version"] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {"name": "awawa", "kind": "prerequisite", "state": state, "detail": detail, "fallback": None},
                    document["items"],
                )

    def test_should_check_the_executable_of_the_configured_client(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ProcessAnswer(stdout="scripted 1.4.2\nbuild 5\n"), "ok", "scripted: scripted 1.4.2"),
            (
                ToolFailure("scripted --version timed out after 10 s"),
                "finding",
                "scripted: scripted --version timed out after 10 s",
            ),
            (ToolNotFound("scripted not on PATH"), "finding", "scripted: scripted not on PATH"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["scripted", "--version"] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {"name": "client", "kind": "prerequisite", "state": state, "detail": detail, "fallback": None},
                    document["items"],
                )

    def test_should_accept_a_client_with_no_executable(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.probe["version_argv"] = None

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "client",
                "kind": "prerequisite",
                "state": "ok",
                "detail": "scripted: no client executable",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_no_client_without_a_configuration(self):
        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "client",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"no configuration at {self.runtime.paths.configuration_file}; run brigade init",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_report_the_error_of_the_configuration_as_a_finding_of_the_client(self):
        # Arrange
        file = self.runtime.paths.configuration_file
        rows = [
            ("a key unknown", 'colour = "blue"\n', f"unknown key colour in {file}"),
            (
                "no client",
                'instructions = "/srv/instructions"\n',
                f"config.toml names no client: set the client key in {file}",
            ),
            ("a client off its shape", "client = 1\n", f"client is an integer, not a string, in {file}"),
            (
                "a trail of zero days",
                'client = "scripted"\ntrail_days = 0\n',
                f"trail_days is 0, not 1 or more, in {file}",
            ),
        ]
        for case, configuration, detail in rows:
            with self.subTest(case=case):
                self.configure(configuration)

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {"name": "client", "kind": "prerequisite", "state": "finding", "detail": detail, "fallback": None},
                    document["items"],
                )

    def test_should_report_each_finding_of_the_configuration(self):
        # Arrange
        self.configure("log_poll_s = 0\n" + CONFIGURATION)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "config",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"log_poll_s is 0, not a positive number, in {self.runtime.paths.configuration_file};"
                " the default of 2 s holds",
                "fallback": None,
            },
            document["items"],
        )


class DoctorSchedulerTest(DoctorTestCase):
    def test_should_check_the_user_systemd_instance(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ToolNotFound("systemctl"), "warning", "systemctl not on PATH"),
            (ProcessAnswer(stdout="running\n"), "ok", "user systemd instance running"),
            (ProcessAnswer(stdout=""), "warning", "no user systemd instance"),
            (ProcessAnswer(stdout="offline\n"), "warning", "no user systemd instance (offline)"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["systemctl",] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "scheduler",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "a cron line, or brigade tick --loop",
                    },
                    document["items"],
                )


class DoctorLingerTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.lingering = {
            "name": "linger",
            "kind": "optional",
            "state": "ok",
            "detail": "the user systemd instance lingers",
            "fallback": "the tick fires only while a session of the user is open",
        }

    def test_should_read_the_linger_of_the_user_when_the_probe_chooses_systemd(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ProcessAnswer(stdout="Linger=yes\n"), "ok", "the user systemd instance lingers"),
            (
                ProcessAnswer(stdout="Linger=no\n"),
                "warning",
                "no linger: the timer stops at logout; run loginctl enable-linger",
            ),
            (ToolNotFound("loginctl"), "warning", "loginctl not on PATH"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["loginctl", "show-user", "ada", "--property=Linger"] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "linger",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "the tick fires only while a session of the user is open",
                    },
                    document["items"],
                )

    def test_should_read_the_linger_of_the_user_when_the_configuration_names_systemd(self):
        # Arrange
        self.configure('scheduler = "systemd"\n' + CONFIGURATION)
        self.answers["systemctl",] = ProcessAnswer(stdout="offline\n")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(self.lingering, document["items"])

    def test_should_not_read_the_linger_for_another_scheduler(self):
        # Arrange
        rows = [
            (
                "cron in the configuration",
                'scheduler = "cron"\n' + CONFIGURATION,
                "running\n",
                {
                    "name": "scheduler",
                    "kind": "optional",
                    "state": "ok",
                    "detail": "user systemd instance running",
                    "fallback": "a cron line, or brigade tick --loop",
                },
            ),
            (
                "cron by the probe",
                CONFIGURATION,
                "offline\n",
                {
                    "name": "scheduler",
                    "kind": "optional",
                    "state": "warning",
                    "detail": "no user systemd instance (offline)",
                    "fallback": "a cron line, or brigade tick --loop",
                },
            ),
        ]
        for case, configuration, systemd_state, scheduler in rows:
            with self.subTest(case=case):
                self.configure(configuration)
                self.answers["systemctl",] = ProcessAnswer(stdout=systemd_state)

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertEqual(
                    document["items"][1:],
                    [
                        {
                            "name": "git",
                            "kind": "prerequisite",
                            "state": "ok",
                            "detail": "2.47.0 (no floor)",
                            "fallback": None,
                        },
                        {
                            "name": "awawa",
                            "kind": "prerequisite",
                            "state": "ok",
                            "detail": "2.8.1 (floor 2.7)",
                            "fallback": None,
                        },
                        {
                            "name": "client",
                            "kind": "prerequisite",
                            "state": "ok",
                            "detail": "scripted: scripted 1.4.2",
                            "fallback": None,
                        },
                        scheduler,
                        {
                            "name": "forge",
                            "kind": "optional",
                            "state": "ok",
                            "detail": "no registered project on a forge",
                            "fallback": "local mode without a forge",
                        },
                        {
                            "name": "awawa-web",
                            "kind": "optional",
                            "state": "ok",
                            "detail": "on PATH",
                            "fallback": "the dashboard's corpus view only",
                        },
                        {
                            "name": "instructions",
                            "kind": "optional",
                            "state": "ok",
                            "detail": "lint --strict clean in /srv/instructions",
                            "fallback": "built-in roles and no instructions package",
                        },
                    ],
                )

    def test_should_leave_the_exit_code_at_0_when_the_user_does_not_linger(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.answers["loginctl", "show-user", "ada", "--property=Linger"] = ProcessAnswer(stdout="Linger=no\n")

        # Act
        exit_code = COMMAND.decide_exit_code(doctor(self.no_option, self.runtime))

        # Assert
        self.assertEqual(exit_code, 0)


class DoctorForgeTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")

    def test_should_check_the_forge_as_the_cli_login(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ToolNotFound("gh"), "ada-bot", "warning", "gh not on PATH"),
            (None, "ada-bot", "warning", "gh printed no token for ada-bot"),
            (TOKEN, ToolNotFound("gh"), "warning", "gh not on PATH"),
            (TOKEN, None, "warning", "gh logged in to no account"),
            (TOKEN, "ada-bot", "ok", "gh as ada-bot"),
        ]
        for environment, account, state, detail in rows:
            with self.subTest(detail=detail, account=account):
                self.forge.environments["ada-bot"] = environment
                self.forge.account = account

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "forge",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "local mode without a forge",
                    },
                    document["items"],
                )

    def test_should_check_the_forge_unbound_when_no_cli_login_is_configured(self):
        # Arrange
        self.configure('client = "scripted"\n')
        self.forge.account = "octocat"

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "forge",
                "kind": "optional",
                "state": "ok",
                "detail": "gh as octocat",
                "fallback": "local mode without a forge",
            },
            document["items"],
        )

    def test_should_warn_of_a_project_whose_main_branch_requires_no_check_while_every_check_run_counts(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.forge.required_checks = []

        # Act
        items = select_items_named(doctor(self.no_option, self.runtime), "checks")

        # Assert
        self.assertEqual(
            items,
            [
                {
                    "name": "checks",
                    "kind": "optional",
                    "state": "warning",
                    "detail": "app: main requires no check on the forge, so every check run counts; set the required"
                    " checks of main on the forge, or COUNT_ALL_CHECKS_WHEN_NONE_REQUIRED false on @PROJECT.app",
                    "fallback": "a check run the forge does not require holds the merges",
                }
            ],
        )

    def test_should_not_warn_of_the_checks_of_a_project_that_requires_one_or_counts_none(self):
        for case, required, project in [
            ("a check required", ["tests"], PROJECT_ON_GITHUB),
            ("every check run optional", [], PROJECT_ON_GITHUB_COUNTING_NO_OPTIONAL_CHECK),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.configure(CONFIGURATION)
                self.forge.required_checks = required
                self.answers["awawa", "show", "@PROJECT.app"] = ProcessAnswer(stdout=project)

                # Act
                items = select_items_named(doctor(self.no_option, self.runtime), "checks")

                # Assert
                self.assertEqual(items, [])

    def test_should_not_ask_the_required_checks_of_a_forge_that_does_not_answer(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.forge.account = ToolNotFound("gh")
        self.forge.required_checks = []

        # Act
        items = select_items_named(doctor(self.no_option, self.runtime), "checks")

        # Assert
        self.assertEqual(items, [])

    def test_should_warn_that_the_required_checks_of_a_project_are_unreadable(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.forge.required_checks = BrigadeError("gh api exited 1: HTTP 502")

        # Act
        items = select_items_named(doctor(self.no_option, self.runtime), "checks")

        # Assert
        self.assertEqual(
            items,
            [
                {
                    "name": "checks",
                    "kind": "optional",
                    "state": "warning",
                    "detail": "app: required checks unreadable: gh api exited 1: HTTP 502",
                    "fallback": "a check run the forge does not require holds the merges",
                }
            ],
        )

    def test_should_check_each_login_with_the_keys_bound_to_it(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ToolNotFound("gh"), "warning", "gh not on PATH for rev-bot, bound to review"),
            (None, "warning", "gh printed no token for rev-bot, bound to review"),
            (TOKEN, "ok", "rev-bot for review"),
        ]
        for environment, state, detail in rows:
            with self.subTest(detail=detail):
                self.forge.environments["rev-bot"] = environment

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "forge login",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "the commands acting as it stop",
                    },
                    document["items"],
                )

    def test_should_name_every_key_bound_to_one_login(self):
        # Arrange
        self.configure(CONFIGURATION)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "forge login",
                "kind": "optional",
                "state": "ok",
                "detail": "ada-bot for cli, build",
                "fallback": "the commands acting as it stop",
            },
            document["items"],
        )

    def test_should_read_the_token_of_each_login_once_before_asking_the_account(self):
        # Arrange
        self.configure(CONFIGURATION)

        # Act
        doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(
            self.forge.questions,
            [("read_login_environment", "ada-bot"), ("read_login_environment", "rev-bot"), ("describe_account",)],
        )


class DoctorWithoutAProjectOnAForgeTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.configure(CONFIGURATION)
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        self.answers["awawa", "status", "PROJECT"] = ProcessAnswer(
            stdout=json.dumps({"entities": [{"type": "PROJECT", "name": "lib"}]})
        )

    def test_should_report_the_local_mode_as_the_forge(self):
        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "forge",
                "kind": "optional",
                "state": "ok",
                "detail": "no registered project on a forge",
                "fallback": "local mode without a forge",
            },
            document["items"],
        )

    def test_should_ask_the_forge_nothing(self):
        # Act
        doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(self.forge.questions, [])


class DoctorOfAnUnreadableRegistryTest(DoctorTestCase):
    def test_should_warn_that_the_projects_are_unreadable(self):
        # Arrange
        self.configure(CONFIGURATION)
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        self.answers["awawa", "status", "PROJECT"] = ToolFailure("awawa status PROJECT timed out after 30 s")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "forge",
                "kind": "optional",
                "state": "warning",
                "detail": "PROJECT unreadable: awawa status PROJECT timed out after 30 s",
                "fallback": "local mode without a forge",
            },
            document["items"],
        )


class DoctorOfAnUnreadableConfigurationTest(DoctorTestCase):
    def test_should_warn_with_the_error_wherever_the_configuration_is_read(self):
        # Arrange
        self.configure('colour = "blue"\n')
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")
        error = f"unknown key colour in {self.runtime.paths.configuration_file}"
        rows = [
            ("forge", error, "local mode without a forge"),
            ("forge login", error, "the commands acting as it stop"),
            ("review", error, "the review mode of each project unchecked"),
            ("instructions", error, "built-in roles and no instructions package"),
        ]

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        for name, detail, fallback in rows:
            with self.subTest(name=name):
                self.assertIn(
                    {"name": name, "kind": "optional", "state": "warning", "detail": detail, "fallback": fallback},
                    document["items"],
                )

    def test_should_ask_the_forge_nothing(self):
        # Arrange
        self.configure('colour = "blue"\n')

        # Act
        doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(self.forge.questions, [])

    def test_should_name_no_client_and_no_slot_client(self):
        # Arrange
        self.configure('colour = "blue"\n')

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(document["client"], None)
        self.assertEqual(document["slot_clients"], {})


class DoctorClientsTest(DoctorTestCase):
    def test_should_name_the_client_and_the_slots_bound_to_another(self):
        # Arrange
        self.configure(CONFIGURATION)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(document["client"], "scripted")
        self.assertEqual(document["slot_clients"], {"review": "other"})


class DoctorReviewTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.configure('client = "scripted"\n[forge_accounts]\nbuild = "ada-bot"\nreview = "ada-bot"\n')
        self.approval_warning = {
            "name": "review",
            "kind": "optional",
            "state": "warning",
            "detail": "app reviews by approval without distinct logins for build and review",
            "fallback": "GitHub refuses the approval of the review slot",
        }

    def test_should_warn_of_a_project_reviewed_by_approval_without_distinct_logins(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")
        rows = [
            ("both slots on one login", '[forge_accounts]\nbuild = "ada-bot"\nreview = "ada-bot"\n'),
            ("the review slot unbound", '[forge_accounts]\nbuild = "ada-bot"\n'),
            ("the build slot unbound", '[forge_accounts]\nreview = "ada-bot"\n'),
        ]
        for case, forge_accounts in rows:
            with self.subTest(case=case):
                self.configure('client = "scripted"\n' + forge_accounts)

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(self.approval_warning, document["items"])

    def test_should_warn_of_a_project_reviewed_by_approval_when_no_configuration_binds_the_slots(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")
        self.runtime.paths.configuration_file.unlink()

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(self.approval_warning, document["items"])

    def test_should_not_warn_of_a_project_reviewed_otherwise_than_by_approval(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "review",
                "kind": "optional",
                "state": "warning",
                "detail": "lib reviews by approval without distinct logins for build and review",
                "fallback": "GitHub refuses the approval of the review slot",
            },
            document["items"],
        )

    def test_should_not_read_the_policies_with_distinct_logins(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")
        self.configure(CONFIGURATION)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(self.approval_warning, document["items"])

    def test_should_not_read_the_policies_without_the_operational_corpus(self):
        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(self.approval_warning, document["items"])

    def test_should_warn_that_the_policies_are_unreadable(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")
        self.answers["awawa", "status", "POLICY"] = ToolFailure("awawa status POLICY timed out after 30 s")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "review",
                "kind": "optional",
                "state": "warning",
                "detail": "POLICY unreadable: awawa status POLICY timed out after 30 s",
                "fallback": "the review mode of each project unchecked",
            },
            document["items"],
        )


class DoctorAwawaWebTest(DoctorTestCase):
    def test_should_check_awawa_web_on_the_path(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [(ToolNotFound("awawa-web"), "warning", "not on PATH"), (ProcessAnswer(), "ok", "on PATH")]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["awawa-web",] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "awawa-web",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "the dashboard's corpus view only",
                    },
                    document["items"],
                )


class DoctorInstructionsTest(DoctorTestCase):
    def test_should_lint_the_instructions_configured(self):
        # Arrange
        self.configure(CONFIGURATION)
        rows = [
            (ProcessAnswer(), "ok", "lint --strict clean in /srv/instructions"),
            (ProcessAnswer(exit_code=1), "warning", "lint --strict fails in /srv/instructions"),
            (ToolFailure("awawa lint timed out after 30 s"), "warning", "awawa lint timed out after 30 s"),
        ]
        for answer, state, detail in rows:
            with self.subTest(detail=detail):
                self.answers["awawa", "lint"] = answer

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "instructions",
                        "kind": "optional",
                        "state": state,
                        "detail": detail,
                        "fallback": "built-in roles and no instructions package",
                    },
                    document["items"],
                )

    def test_should_warn_that_no_instructions_are_configured(self):
        # Arrange
        rows = [("without a configuration", None), ("with a configuration naming none", 'client = "scripted"\n')]
        for case, configuration in rows:
            with self.subTest(case=case):
                if configuration is not None:
                    self.configure(configuration)

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "instructions",
                        "kind": "optional",
                        "state": "warning",
                        "detail": "none configured",
                        "fallback": "built-in roles and no instructions package",
                    },
                    document["items"],
                )


class DoctorStepsTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.configure(CONFIGURATION)
        self.steps_warning = {
            "name": "turns",
            "kind": "optional",
            "state": "warning",
            "detail": "scripted counts no turns: the budget is held on the clock and the run cut at its limit",
            "fallback": "the wall-time limit of each run",
        }

    def test_should_warn_of_a_client_that_counts_no_steps(self):
        # Arrange
        self.probe["features"] = []

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(self.steps_warning, document["items"])

    def test_should_not_warn_when_no_client_could_be_probed(self):
        # Arrange
        self.runtime.paths.configuration_file.unlink()

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertEqual(
            document["items"][-1],
            {
                "name": "instructions",
                "kind": "optional",
                "state": "warning",
                "detail": "none configured",
                "fallback": "built-in roles and no instructions package",
            },
        )

    def test_should_not_warn_of_a_client_counting_steps(self):
        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(self.steps_warning, document["items"])


class DoctorSchemaTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.configure(CONFIGURATION)
        self.schema_warning = {
            "name": "schema",
            "kind": "optional",
            "state": "warning",
            "detail": f"{self.runtime.paths.schema_file} differs from the shipped schema",
            "fallback": "run brigade init: it upgrades the schema to the shipped one, every entity kept",
        }

    def test_should_warn_of_a_schema_that_differs_from_the_shipped_one(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(self.schema_warning, document["items"])

    def test_should_list_a_retired_key_of_the_configuration_with_its_new_name(self):
        # Arrange
        self.configure("seconds_per_step = 30\n" + CONFIGURATION)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "config",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "seconds_per_step is now named seconds_per_turn",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_list_a_retired_field_of_the_schema_with_its_new_name(self):
        # Arrange
        self.runtime.paths.schema_file.write_text("SCHEMA POLICY\n\tFIELD VERIFY_ROUNDS uint\n")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "schema",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "POLICY.VERIFY_ROUNDS is now named POLICY.REPAIR_ROUNDS",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_warn_of_the_shipped_schema(self):
        # Arrange
        self.runtime.paths.schema_file.write_bytes(SHIPPED_SCHEMA.read_bytes())

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(self.schema_warning, document["items"])


class DoctorCheckOfACheckoutTest(DoctorTestCase):
    def test_should_warn_that_the_checkout_is_behind_its_upstream(self):
        # Arrange
        self.configure(CONFIGURATION)
        checkout = Path(self.root.name).resolve() / "checkout"
        (checkout / "brigade").mkdir(parents=True)
        paths = dataclasses.replace(self.runtime.paths, package_file=checkout / "brigade" / "__init__.py")
        runtime = dataclasses.replace(self.runtime, paths=paths)
        self.answers.update(GIT_ANSWERS)

        # Act
        document = doctor(self.no_option, runtime)

        # Assert
        self.assertIn(
            {
                "name": "checkout",
                "kind": "optional",
                "state": "warning",
                "detail": f"{checkout} at de446f3, 1 behind origin/main at 8885daa",
                "fallback": "git pull in the checkout",
            },
            document["items"],
        )

    def test_should_report_nothing_of_a_checkout_up_to_date(self):
        # Arrange
        self.configure(CONFIGURATION)
        checkout = Path(self.root.name).resolve() / "checkout"
        (checkout / "brigade").mkdir(parents=True)
        paths = dataclasses.replace(self.runtime.paths, package_file=checkout / "brigade" / "__init__.py")
        runtime = dataclasses.replace(self.runtime, paths=paths)
        self.answers.update(GIT_ANSWERS)
        self.answers["git", "rev-parse"] = ProcessAnswer(stdout="de446f3\n")
        self.answers["git", "rev-list"] = ProcessAnswer(stdout="0\t0\n")

        # Act
        document = doctor(self.no_option, runtime)

        # Assert
        self.assertEqual(
            document["items"][-1],
            {
                "name": "instructions",
                "kind": "optional",
                "state": "ok",
                "detail": "lint --strict clean in /srv/instructions",
                "fallback": "built-in roles and no instructions package",
            },
        )


class DoctorSlotsTest(DoctorTestCase):
    def test_should_find_a_slot_bound_to_an_agent_the_instructions_do_not_declare(self):
        # Arrange
        self.configure(CONFIGURATION + '[slots]\nbuild = "ada"\n')

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "slots",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "slots.build: @AGENT.ada is not defined in /srv/instructions",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_find_a_slot_bound_to_an_agent_the_instructions_declare(self):
        # Arrange
        self.configure(CONFIGURATION + '[slots]\nbuild = "ada"\n')
        self.entities["AGENT"] = {"ada": [("WORK", "the delivery of a task")]}

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "slots",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "slots.build: @AGENT.ada is not defined in /srv/instructions",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_slot_bound_without_an_instructions_corpus(self):
        # Arrange
        self.configure('client = "scripted"\n[slots]\nbuild = "ada"\n')

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "slots",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"slots.build binds ada but no instructions corpus is set in "
                f"{self.runtime.paths.configuration_file}",
                "fallback": None,
            },
            document["items"],
        )


class DoctorSlotClientsTest(DoctorTestCase):
    def test_should_find_a_slot_bound_to_a_client_no_adapter_answers(self):
        # Arrange
        self.configure('client = "scripted"\ninstructions = "/srv/instructions"\n[slot_clients]\nreview = "ghost"\n')

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "slot_clients",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "slot_clients.review: no client adapter ghost: no built-in module and no "
                "brigade-client-ghost on PATH",
                "fallback": None,
            },
            document["items"],
        )


class DoctorProjectsTest(DoctorTestCase):
    def setUp(self):
        super().setUp()
        self.configure(CONFIGURATION)
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        for registered in (("status", "PROJECT"), ("show", "@PROJECT.app"), ("show", "@PROJECT.lib")):
            del self.answers["awawa", *registered]
        self.project = Path(self.root.name) / "app"
        self.project.mkdir()
        tools = Path(self.root.name) / "tools"
        tools.mkdir()
        (tools / "make").write_text("#!/bin/sh\n")
        (tools / "make").chmod(EXECUTABLE)
        paths = dataclasses.replace(self.runtime.paths, executable_search_path=str(tools))
        self.runtime = dataclasses.replace(self.runtime, paths=paths)
        self.answers["git", "rev-parse", "--verify", "--quiet", "refs/heads/main"] = ProcessAnswer()
        self.answers["git", "rev-parse", "--verify", "--quiet", "refs/heads/trunk"] = ProcessAnswer(exit_code=1)

    def register(self, *fields):
        self.entities["PROJECT"] = {"app": [("PATH", str(self.project)), ("MAIN", "main"), *fields]}

    def test_should_find_a_project_whose_client_no_adapter_answers(self):
        # Arrange
        self.register(("CLIENT", "ghost"))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: no client adapter ghost: no built-in module and no brigade-client-ghost on "
                "PATH",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_project_whose_roleset_holds_no_role_file(self):
        # Arrange
        self.register(("ROLESET", "roles"))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"@PROJECT.app: ROLESET roles holds no role file in {self.project / 'roles'}",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_find_a_project_whose_roleset_resolves(self):
        # Arrange
        (self.project / "roles").mkdir()
        (self.project / "roles" / "builder.md").write_text("---\nname: builder\n---\n")
        shared = Path(self.root.name) / "shared-roles"
        shared.mkdir()
        (shared / "builder.md").write_text("---\nname: builder\n---\n")
        rows = [
            ("builtin", self.project / "builtin"),
            ("corpus", self.project / "corpus"),
            ("roles", self.project / "roles"),
            (str(shared), shared),
        ]
        for roleset, location in rows:
            with self.subTest(roleset=roleset):
                self.register(("ROLESET", roleset))

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertNotIn(
                    {
                        "name": "project",
                        "kind": "prerequisite",
                        "state": "finding",
                        "detail": f"@PROJECT.app: ROLESET {roleset} holds no role file in {location}",
                        "fallback": None,
                    },
                    document["items"],
                )

    def test_should_find_a_project_whose_path_does_not_exist_and_check_nothing_inside_it(self):
        # Arrange
        gone = Path(self.root.name) / "gone"
        self.entities["PROJECT"] = {"app": [("PATH", str(gone)), ("MAIN", "main")]}
        self.answers["git", "rev-parse", "--verify", "--quiet", "refs/heads/main"] = ToolNotFound("git not on PATH")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"@PROJECT.app: PATH {gone} does not exist",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_project_whose_main_is_not_a_branch_of_its_repository(self):
        # Arrange
        self.entities["PROJECT"] = {"app": [("PATH", str(self.project)), ("MAIN", "trunk")]}

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": f"@PROJECT.app: MAIN trunk is not a branch of {self.project}",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_project_whose_main_git_cannot_read(self):
        # Arrange
        self.entities["PROJECT"] = {"app": [("PATH", str(self.project)), ("MAIN", "main")]}
        argv = ("git", "rev-parse", "--verify", "--quiet", "refs/heads/main")
        rows = [
            (
                CommandFailed(argv, 128, "fatal: not a git repository\n"),
                "git rev-parse --verify --quiet refs/heads/main exited 128: fatal: not a git repository",
            ),
            (ToolNotFound("git not on PATH"), "git not on PATH"),
        ]
        for failure, reason in rows:
            with self.subTest(failure=type(failure).__name__):
                self.answers[argv] = failure

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "project",
                        "kind": "prerequisite",
                        "state": "finding",
                        "detail": f"@PROJECT.app: MAIN main cannot be read in {self.project}: {reason}",
                        "fallback": None,
                    },
                    document["items"],
                )

    def test_should_find_a_step_of_a_project_recipe_whose_program_is_no_executable(self):
        # Arrange
        self.register()
        for recipe in ["setup", "acceptance", "heavy", "capture"]:
            with self.subTest(recipe=recipe):
                self.answers.update(create_recipe_answers(self.project, {recipe: (("ghost", "--check"),)}))

                # Act
                document = doctor(self.no_option, self.runtime)

                # Assert
                self.assertIn(
                    {
                        "name": "project",
                        "kind": "prerequisite",
                        "state": "finding",
                        "detail": f"@PROJECT.app: recipe {recipe}, step ghost --check: no executable ghost",
                        "fallback": None,
                    },
                    document["items"],
                )

    def test_should_find_firefox_missing_for_a_project_declaring_a_capture_recipe(self):
        # Arrange
        self.register()
        self.answers.update(create_recipe_answers(self.project, {"capture": (("make", "page", "{page}"),)}))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe capture, the screenshots: no executable firefox",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_find_firefox_missing_once_it_is_on_path(self):
        # Arrange
        self.register()
        self.answers.update(create_recipe_answers(self.project, {"capture": (("make", "page", "{page}"),)}))
        firefox = Path(self.runtime.paths.executable_search_path) / "firefox"
        firefox.write_text("#!/bin/sh\n")
        firefox.chmod(EXECUTABLE)

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe capture, the screenshots: no executable firefox",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_look_for_firefox_for_a_project_declaring_no_capture_recipe(self):
        # Arrange
        self.register()
        self.answers.update(create_recipe_answers(self.project, {"acceptance": (("make", "check"),)}))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe capture, the screenshots: no executable firefox",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_find_a_step_of_a_project_recipe_whose_program_is_an_executable_on_path(self):
        # Arrange
        self.register()
        self.answers.update(create_recipe_answers(self.project, {"acceptance": (("make", "check"),)}))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe acceptance, step make check: no executable make",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_find_a_step_of_a_project_recipe_running_a_script_the_project_versions(self):
        # Arrange
        (self.project / "scripts").mkdir()
        (self.project / "scripts" / "check").write_text("#!/bin/sh\n")
        (self.project / "scripts" / "check").chmod(EXECUTABLE)
        self.register()
        self.answers.update(create_recipe_answers(self.project, {"acceptance": (("scripts/check", "--fast"),)}))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe acceptance, step scripts/check --fast: no executable scripts/check",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_step_of_a_project_recipe_with_an_empty_argv(self):
        # Arrange
        recipes = self.project / ".brigade" / "recipes"
        recipes.mkdir(parents=True)
        (recipes / "setup.toml").write_text(SETUP_RECIPE_WITH_AN_EMPTY_ARGV)
        self.register(("MODE", "none"))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipe setup, a step with an empty argv",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_a_recipe_of_a_project_holding_a_step_that_is_no_command_step(self):
        # Arrange
        recipes = self.project / ".brigade" / "recipes"
        recipes.mkdir(parents=True)
        (recipes / "setup.toml").write_text(SETUP_RECIPE_WITH_A_GATE_STEP)
        self.register(("MODE", "none"))

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipes unreadable: the recipe setup of the project: steps[0].kind is"
                " 'gate', not one of command",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_the_recipes_of_a_project_unreadable(self):
        # Arrange
        self.register()
        self.answers["awawa", "status", "--json", str(self.project)] = ToolFailure(
            "awawa status --json timed out after 30 s"
        )

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "@PROJECT.app: recipes unreadable: awawa status --json timed out after 30 s",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_find_the_registry_unreadable(self):
        # Arrange
        self.answers["awawa", "status", "PROJECT"] = ToolFailure("awawa status PROJECT timed out after 30 s")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "PROJECT unreadable: awawa status PROJECT timed out after 30 s",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_not_read_the_registry_without_the_operational_corpus(self):
        # Arrange
        self.runtime.paths.schema_file.unlink()
        self.answers["awawa", "status", "PROJECT"] = ToolFailure("awawa status PROJECT timed out after 30 s")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn(
            {
                "name": "project",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "PROJECT unreadable: awawa status PROJECT timed out after 30 s",
                "fallback": None,
            },
            document["items"],
        )


class DoctorRequestTest(unittest.TestCase):
    def test_should_take_the_options_as_they_are(self):
        # Arrange
        options = argparse.Namespace(json=True)

        # Act
        request = COMMAND.read_request(options)

        # Assert
        self.assertEqual(request, argparse.Namespace(json=True))


class DoctorExitCodeTest(unittest.TestCase):
    def test_should_exit_1_on_a_finding_and_0_otherwise(self):
        # Arrange
        rows = [("finding", 1), ("warning", 0)]
        for state, expected in rows:
            with self.subTest(state=state):
                document = {"items": [{"name": "git", "kind": "prerequisite", "state": state}]}

                # Act
                exit_code = COMMAND.decide_exit_code(document)

                # Assert
                self.assertEqual(exit_code, expected)


class DoctorTextTest(unittest.TestCase):
    def test_should_print_the_prerequisites_the_optional_items_and_the_count_of_fallbacks(self):
        # Arrange
        document = {
            "slot_clients": {"review": "other"},
            "items": [
                {"name": "python", "kind": "prerequisite", "state": "ok", "detail": "3.11.4", "fallback": None},
                {"name": "awawa", "kind": "prerequisite", "state": "finding", "detail": "dev", "fallback": None},
                {"name": "scheduler", "kind": "optional", "state": "ok", "detail": "running", "fallback": "cron"},
                {"name": "awawa-web", "kind": "optional", "state": "warning", "detail": "absent", "fallback": "none"},
                {"name": "forge", "kind": "optional", "state": "warning", "detail": "no gh", "fallback": "local"},
            ],
        }

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(
            text,
            "prerequisites\n"
            "ok       python       3.11.4\n"
            "finding  awawa        dev\n"
            "optional\n"
            "ok       scheduler    running                             else: cron\n"
            "warning  awawa-web    absent                              fallback: none\n"
            "warning  forge        no gh                               fallback: local\n"
            "slot review runs on other\n"
            "\n"
            "doctor: 1 of 2 prerequisites ok · 2 optional items on their fallback",
        )

    def test_should_print_a_detail_wider_than_its_column_whole(self):
        # Arrange
        document = {
            "slot_clients": {},
            "items": [
                {
                    "name": "instructions",
                    "kind": "optional",
                    "state": "ok",
                    "detail": "lint --strict clean in /home/ada/.ai/instructions",
                    "fallback": "built-in roles",
                }
            ],
        }

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(
            text,
            "prerequisites\n"
            "optional\n"
            "ok       instructions lint --strict clean in /home/ada/.ai/instructions else: built-in roles\n"
            "\n"
            "doctor: 0 of 0 prerequisites ok · 0 optional items on their fallback",
        )

    def test_should_count_a_single_optional_item_on_its_fallback(self):
        # Arrange
        document = {
            "slot_clients": {},
            "items": [
                {"name": "forge", "kind": "optional", "state": "warning", "detail": "no gh", "fallback": "local"}
            ],
        }

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(
            text,
            "prerequisites\n"
            "optional\n"
            "warning  forge        no gh                               fallback: local\n"
            "\n"
            "doctor: 0 of 0 prerequisites ok · 1 optional item on its fallback",
        )


class DoctorOnRegisteredToolsTest(DoctorTestCase):
    def test_should_report_a_registered_tool_with_what_it_overrides(self):
        # Arrange
        root = Path(self.root.name)
        create_executable(root / "opt" / "node")
        self.runtime.paths.configuration_file.write_text(
            f'{CONFIGURATION}[tools]\nnode = "{root}/opt/node"\n', encoding="utf-8"
        )

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "tool",
                "kind": "prerequisite",
                "state": "ok",
                "detail": f"node is {root}/opt/node, which overrides nothing on the PATH",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_report_a_finding_for_a_registered_path_not_found(self):
        # Arrange
        self.runtime.paths.configuration_file.write_text(
            f'{CONFIGURATION}[tools]\nnpm = "/nonexistent/npm"\n', encoding="utf-8"
        )

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertIn(
            {
                "name": "tool",
                "kind": "prerequisite",
                "state": "finding",
                "detail": "npm is not found at /nonexistent/npm: the PATH is used in its place",
                "fallback": None,
            },
            document["items"],
        )

    def test_should_report_no_tool_of_a_configuration_that_cannot_be_read(self):
        # Arrange
        self.runtime.paths.configuration_file.write_text("[tools\n", encoding="utf-8")

        # Act
        document = doctor(self.no_option, self.runtime)

        # Assert
        self.assertNotIn('"name": "tool"', json.dumps(document["items"]))
