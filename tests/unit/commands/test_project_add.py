import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from brigade.commands.project_add import COMMAND, project_add
from brigade.errors import BrigadeError, UsageError
from brigade.registry.render_project_schema import render_area_schema
from brigade.system.run_process import ProcessRecord, ProcessRequest
from tests.unit.commands.command_runtime import ProcessAnswer, ScriptedProcessRunner, answer, refuse_process
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.terminal_double import TerminalDouble

NO_PROJECT = json.dumps({"entities": []})
APP_PROJECT = json.dumps({"entities": [{"type": "PROJECT", "name": "app"}]})
ELSEWHERE = json.dumps(
    {"fields": [{"name": "PATH", "atoms": ['"/srv/elsewhere"']}, {"name": "STATUS", "atoms": ["active"]}]}
)
LIB_AND_APP = (
    'PROJECT lib\n\tPATH "/srv/lib"\n\tSTATUS active\n\nPROJECT app\n\tPATH "/srv/elsewhere"\n\tSTATUS active\n'
)
AREA_ANCHORS_WARNING = (
    "brigade project add: in area the lint does not check the IMPL anchors;"
    " the promotion check at the preflight is their only check"
)


def _create_request(path: Path, **options) -> argparse.Namespace:
    return argparse.Namespace(
        path=str(path),
        name=options.get("name"),
        force=options.get("force", False),
        init_corpus=options.get("init_corpus", False),
        corpus=options.get("corpus"),
        corpus_mode=options.get("corpus_mode"),
        yes=options.get("yes", False),
    )


class _ForgeOpeningPullRequest12Double:
    def open_pull_request(self, request: dict, runtime) -> dict:
        return {"number": 12}


class ProjectAddTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        root = Path(self.root.name).resolve()
        self.repository = root / "app"
        self.repository.mkdir()
        self.answers = {
            ("git", "rev-parse", "--git-dir"): ProcessAnswer(stdout=".git\n"),
            ("git", "symbolic-ref"): ProcessAnswer(stdout="origin/main\n"),
            ("git", "remote", "get-url"): ProcessAnswer(stdout="git@github.com:acme/app.git\n"),
            ("git", "ls-files"): ProcessAnswer(stdout="corpus/tasks.awawa\0corpus/decisions.awawa\0"),
            ("awawa", "status", "PROJECT"): ProcessAnswer(stdout=NO_PROJECT),
            ("awawa", "fmt"): ProcessAnswer(),
            ("awawa", "lint"): ProcessAnswer(),
            ("git", "add"): ProcessAnswer(),
            ("git", "diff"): ProcessAnswer(exit_code=1),
            ("git", "commit"): ProcessAnswer(),
        }
        self.runtime = create_test_runtime(create_test_paths(root), run_process=ScriptedProcessRunner(self.answers).run)
        self.runtime.paths.config_root.mkdir(parents=True)
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        self.registry = self.runtime.paths.config_root / "projects.awawa"

    def test_should_register_the_repository_with_what_it_discovered(self):
        # Arrange
        request = _create_request(self.repository, corpus_mode="control")

        # Act
        document = project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "action": "added",
                "project": {
                    "name": "app",
                    "fields": [
                        {"name": "PATH", "value": str(self.repository)},
                        {"name": "REMOTE", "value": "acme/app"},
                        {"name": "MAIN", "value": "main"},
                        {"name": "CORPUS", "value": "corpus"},
                        {"name": "FORGE", "value": "github"},
                        {"name": "STATUS", "value": "active"},
                    ],
                },
                "removed": [],
                "installed_corpus": None,
            },
        )

    def test_should_write_the_project_entity_in_the_registry(self):
        # Arrange
        request = _create_request(self.repository, name="tidepool", corpus_mode="control")

        # Act
        project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            self.registry.read_text(),
            f'PROJECT tidepool\n\tPATH "{self.repository}"\n\tREMOTE "acme/app"\n\tMAIN "main"\n\tCORPUS "corpus"\n'
            '\tFORGE "github"\n\tSTATUS active\n',
        )

    def test_should_replace_the_project_of_the_same_name_when_forced(self):
        # Arrange
        self.answers["awawa", "status", "PROJECT"] = ProcessAnswer(stdout=APP_PROJECT)
        self.answers["awawa", "show", "@PROJECT.app"] = ProcessAnswer(stdout=ELSEWHERE)
        self.registry.write_text(LIB_AND_APP)
        request = _create_request(self.repository, force=True, corpus_mode="control")

        # Act
        document = project_add(request, self.runtime)

        # Assert
        self.assertEqual(document["action"], "replaced")
        self.assertEqual(
            self.registry.read_text(),
            f'PROJECT lib\n\tPATH "/srv/lib"\n\tSTATUS active\n\nPROJECT app\n\tPATH "{self.repository}"\n'
            '\tREMOTE "acme/app"\n\tMAIN "main"\n\tCORPUS "corpus"\n'
            '\tFORGE "github"\n\tSTATUS active\n',
        )

    def test_should_refuse_a_name_already_registered_unless_forced(self):
        # Arrange
        self.answers["awawa", "status", "PROJECT"] = ProcessAnswer(stdout=APP_PROJECT)
        self.answers["awawa", "show", "@PROJECT.app"] = ProcessAnswer(stdout=ELSEWHERE)
        request = _create_request(self.repository, corpus_mode="control")

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "@PROJECT.app is already registered; --force rewrites what is discovered of it and keeps its settings and"
            " its status",
        )

    def test_should_refuse_a_path_already_registered_unless_forced(self):
        # Arrange
        self.answers["awawa", "status", "PROJECT"] = ProcessAnswer(
            stdout=json.dumps({"entities": [{"type": "PROJECT", "name": "old"}]})
        )
        self.answers["awawa", "show", "@PROJECT.old"] = ProcessAnswer(
            stdout=json.dumps({"fields": [{"name": "PATH", "atoms": [json.dumps(str(self.repository))]}]})
        )
        request = _create_request(self.repository, corpus_mode="control")

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            f"{self.repository} is already registered as @PROJECT.old; --force rewrites what is discovered of it and"
            " keeps its settings and its status",
        )

    def test_should_refuse_a_name_that_is_not_an_identifier(self):
        # Arrange
        request = _create_request(self.repository, name="my app", corpus_mode="control")

        # Act
        with self.assertRaises(UsageError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(str(refusal.exception), "--name my app is not an identifier: letters, digits and _ only")

    def test_should_refuse_a_path_that_is_not_a_git_repository(self):
        # Arrange
        absent = self.repository.parent / "absent"
        request = _create_request(absent, corpus_mode="control")

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(str(refusal.exception), f"{absent} is not a git repository")

    def test_should_write_no_command_of_a_project_whose_configuration_names_scripts(self):
        # Arrange
        (self.repository / "package.json").write_text('{"scripts": {"test": "vitest", "lint": "eslint ."}}')
        (self.repository / "package-lock.json").write_text("{}")
        request = _create_request(self.repository, corpus_mode="control")

        # Act
        document = project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            document["project"]["fields"],
            [
                {"name": "PATH", "value": str(self.repository)},
                {"name": "REMOTE", "value": "acme/app"},
                {"name": "MAIN", "value": "main"},
                {"name": "CORPUS", "value": "corpus"},
                {"name": "FORGE", "value": "github"},
                {"name": "STATUS", "value": "active"},
            ],
        )


class ProjectAddRequestTest(unittest.TestCase):
    def test_should_take_the_options_as_they_are(self):
        # Arrange
        options = argparse.Namespace(path=".", force=False)

        # Act
        request = COMMAND.read_request(options)

        # Assert
        self.assertEqual(request, argparse.Namespace(path=".", force=False))


class ProjectAddExitCodeTest(unittest.TestCase):
    def test_should_exit_0_once_the_project_is_registered(self):
        # Arrange
        document = {"action": "added"}

        # Act
        exit_code = COMMAND.decide_exit_code(document)

        # Assert
        self.assertEqual(exit_code, 0)


class ProjectAddTextTest(unittest.TestCase):
    def test_should_print_the_action_the_fields_of_the_project_and_the_entries_removed(self):
        # Arrange
        document = {
            "action": "replaced",
            "project": {
                "name": "app",
                "fields": [{"name": "PATH", "value": "/srv/app"}, {"name": "MAIN", "value": "main"}],
            },
            "removed": [{"name": "SLOTS", "value": "2"}, {"name": "PUBLIC", "value": "alice"}],
            "installed_corpus": None,
        }

        # Act
        text = COMMAND.render_text(document)

        # Assert
        self.assertEqual(
            text,
            "replaced @PROJECT.app\nPATH        /srv/app\nMAIN        main\n"
            "removed SLOTS       2\nremoved PUBLIC      alice",
        )


class ProjectAddInstalledCorpusTextTest(unittest.TestCase):
    def test_should_print_the_branch_and_what_delivers_it(self):
        for delivery, expected in [
            ({"pull_request": 12, "merge_command": None}, "pull request #12"),
            ({"pull_request": None, "merge_command": "git -C /srv/app merge corpus"}, "git -C /srv/app merge corpus"),
        ]:
            with self.subTest(expected=expected):
                # Arrange
                document = {
                    "action": "added",
                    "project": {"name": "app", "fields": []},
                    "removed": [],
                    "installed_corpus": {"branch": "corpus", **delivery},
                }

                # Act
                text = COMMAND.render_text(document)

                # Assert
                self.assertEqual(text, f"added @PROJECT.app\nbranch corpus\n{expected}")


class ProjectAddInitCorpusTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.repository = root / "app"
        self.repository.mkdir()
        self.answers = {
            ("git", "rev-parse", "--git-dir"): ProcessAnswer(stdout=".git\n"),
            ("git", "rev-parse", "--verify"): ProcessAnswer(exit_code=1),
            ("git", "symbolic-ref"): ProcessAnswer(stdout="origin/main\n"),
            ("git", "remote", "get-url"): ProcessAnswer(stdout="https://git.example.org/acme/app.git\n"),
            ("git", "ls-files"): ProcessAnswer(),
            ("awawa", "status", "PROJECT"): ProcessAnswer(stdout=NO_PROJECT),
            ("awawa", "fmt"): ProcessAnswer(),
            ("awawa", "lint"): ProcessAnswer(),
            ("git", "worktree"): ProcessAnswer(),
            ("git", "switch"): ProcessAnswer(),
            ("git", "fetch"): ProcessAnswer(),
            ("git", "push"): ProcessAnswer(),
            ("git", "add"): ProcessAnswer(),
            ("git", "diff"): ProcessAnswer(exit_code=1),
            ("git", "commit"): ProcessAnswer(),
        }
        self.forge = _ForgeOpeningPullRequest12Double()
        self.paths = create_test_paths(root)
        self.runtime = create_test_runtime(
            self.paths,
            run_process=ScriptedProcessRunner(self.answers).run,
            resolve_plugin=lambda kind, name, **places: self.forge,
        )
        self.runtime.paths.config_root.mkdir(parents=True)
        self.runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        self.runtime.paths.configuration_file.write_text("")
        self.registry = self.runtime.paths.config_root / "projects.awawa"

    def test_should_register_the_folder_of_the_corpus_it_installed(self):
        # Arrange
        request = _create_request(self.repository, init_corpus=True)

        # Act
        project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            self.registry.read_text(),
            f'PROJECT app\n\tPATH "{self.repository}"\n\tREMOTE "acme/app"\n\tMAIN "main"\n\tCORPUS "corpus"\n'
            '\tFORGE "none"\n\tSTATUS active\n',
        )

    def test_should_report_the_branch_and_the_merge_command_on_no_forge(self):
        # Arrange
        request = _create_request(self.repository, init_corpus=True)

        # Act
        document = project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            document["installed_corpus"],
            {
                "branch": "brigade/init-corpus",
                "pull_request": None,
                "merge_command": f"git -C {self.repository} merge brigade/init-corpus",
            },
        )

    def test_should_report_the_pull_request_opened_on_the_forge(self):
        # Arrange
        self.answers["git", "remote", "get-url"] = ProcessAnswer(stdout="https://github.com/acme/app.git\n")
        request = _create_request(self.repository, init_corpus=True)

        # Act
        document = project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            document["installed_corpus"],
            {"branch": "brigade/init-corpus", "pull_request": 12, "merge_command": None},
        )

    def test_should_write_the_corpus_in_the_folder_named(self):
        for given, registered in [("docs/spec/", "docs/spec"), (".", ".")]:
            with self.subTest(given=given):
                # Arrange
                request = _create_request(self.repository, init_corpus=True, corpus=given, force=True)

                # Act
                document = project_add(request, self.runtime)

                # Assert
                self.assertEqual(document["project"]["fields"][3], {"name": "CORPUS", "value": registered})
                schema = self.paths.cache_root / "corpus-installs" / "app" / registered / "_schema.awawa"
                self.assertTrue(schema.is_file(), schema)

    def test_should_refuse_a_repository_already_tracking_a_corpus_file(self):
        # Arrange
        self.answers["git", "ls-files"] = ProcessAnswer(stdout="specs/tasks.awawa\0specs/_schema.awawa\0")
        del self.answers["git", "worktree"]
        request = _create_request(self.repository, init_corpus=True)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            f"{self.repository} already tracks specs/tasks.awawa; --init-corpus would add a second corpus",
        )

    def test_should_refuse_a_project_already_registered_before_writing_a_branch(self):
        # Arrange
        self.answers["awawa", "status", "PROJECT"] = ProcessAnswer(stdout=APP_PROJECT)
        self.answers["awawa", "show", "@PROJECT.app"] = ProcessAnswer(stdout=ELSEWHERE)
        del self.answers["git", "worktree"]
        request = _create_request(self.repository, init_corpus=True)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "@PROJECT.app is already registered; --force rewrites what is discovered of it and keeps its settings and"
            " its status",
        )

    def test_should_refuse_a_corpus_folder_outside_the_repository(self):
        for folder in ["/srv/specs", "../specs", ".."]:
            with self.subTest(folder=folder):
                # Arrange
                request = _create_request(self.repository, init_corpus=True, corpus=folder)

                # Act
                with self.assertRaises(UsageError) as refusal:
                    project_add(request, self.runtime)

                # Assert
                self.assertEqual(str(refusal.exception), f"--corpus {folder} is not a folder inside the repository")

    def test_should_refuse_a_corpus_folder_without_the_installation(self):
        # Arrange
        request = _create_request(self.repository, corpus="specs")

        # Act
        with self.assertRaises(UsageError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(str(refusal.exception), "--corpus names the folder of --init-corpus and needs it")


class ProjectAddOnATrackedCorpusTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.repository = root / "app"
        self.repository.mkdir()
        self.answers = {
            ("git", "rev-parse", "--git-dir"): ProcessAnswer(stdout=".git\n"),
            ("git", "rev-parse", "--verify"): ProcessAnswer(exit_code=1),
            ("git", "symbolic-ref"): ProcessAnswer(stdout="origin/main\n"),
            ("git", "remote", "get-url"): ProcessAnswer(stdout="https://git.example.org/acme/app.git\n"),
            ("git", "ls-files"): ProcessAnswer(stdout="specs/tasks.awawa\0specs/rules.awawa\0"),
            ("awawa", "status", "PROJECT"): ProcessAnswer(stdout=NO_PROJECT),
            ("awawa", "fmt"): ProcessAnswer(),
            ("awawa", "lint"): ProcessAnswer(),
            ("git", "worktree"): ProcessAnswer(),
            ("git", "switch"): ProcessAnswer(),
            ("git", "fetch"): ProcessAnswer(),
            ("git", "add"): ProcessAnswer(),
            ("git", "diff"): ProcessAnswer(exit_code=1),
            ("git", "commit"): ProcessAnswer(),
        }
        self.root = root

    def add(self, terminal=None, **options) -> dict:
        request = _create_request(self.repository, **options)
        arguments = {} if terminal is None else {"ask_on_terminal": terminal.ask}
        runtime = create_test_runtime(
            create_test_paths(self.root), run_process=ScriptedProcessRunner(self.answers).run, **arguments
        )
        runtime.paths.config_root.mkdir(parents=True, exist_ok=True)
        runtime.paths.schema_file.write_text("SCHEMA PROJECT\n")
        runtime.paths.configuration_file.write_text("")
        return project_add(request, runtime)

    def assert_registered_field(self, document: dict, name: str, value: str) -> None:
        self.assertIn({"name": name, "value": value}, document["project"]["fields"])

    def test_should_exit_2_naming_the_option_when_no_terminal_can_answer(self):
        # Arrange
        no_terminal = None

        # Act
        with self.assertRaises(UsageError) as refusal:
            self.add(no_terminal)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            f"{self.repository} tracks specs/tasks.awawa: --corpus-mode control|area says how brigade uses it",
        )

    def test_should_keep_the_corpus_of_the_project_in_control_when_the_option_says_so(self):
        # Act
        document = self.add(corpus_mode="control")

        # Assert
        self.assert_registered_field(document, "CORPUS", "specs")
        self.assertNotIn({"name": "MODE", "value": "control"}, document["project"]["fields"])
        self.assertIsNone(document["installed_corpus"])

    def test_should_confine_brigade_to_its_own_folder_when_the_option_says_area(self):
        # Act
        document = self.add(corpus_mode="area")

        # Assert
        self.assert_registered_field(document, "CORPUS", "brigade")
        self.assert_registered_field(document, "MODE", "area")

    def test_should_warn_that_the_preflight_is_the_only_check_of_the_anchors_in_an_area(self):
        # Arrange
        warnings = io.StringIO()

        # Act
        with contextlib.redirect_stderr(warnings):
            self.add(corpus_mode="area")

        # Assert
        self.assertEqual(warnings.getvalue(), f"{AREA_ANCHORS_WARNING}\n")

    def test_should_not_warn_of_the_anchors_in_control(self):
        # Arrange
        warnings = io.StringIO()

        # Act
        with contextlib.redirect_stderr(warnings):
            self.add(corpus_mode="control")

        # Assert
        self.assertEqual(warnings.getvalue(), "")

    def test_should_take_the_folder_of_the_corpus_option_over_the_default(self):
        for mode, expected in [("control", "docs/spec"), ("area", "docs/spec")]:
            with self.subTest(mode=mode):
                # Act
                document = self.add(corpus_mode=mode, corpus="docs/spec")

                # Assert
                self.assert_registered_field(document, "CORPUS", expected)

    def test_should_ask_the_mode_then_the_folder_on_a_terminal(self):
        # Arrange
        terminal = TerminalDouble("area", "atelier")

        # Act
        document = self.add(terminal)

        # Assert
        self.assertEqual(terminal.questions, ["Corpus mode, control or area: ", "Corpus folder [brigade]: "])
        self.assert_registered_field(document, "CORPUS", "atelier")

    def test_should_keep_the_folder_proposed_when_the_terminal_answer_is_empty(self):
        # Arrange
        terminal = TerminalDouble("control", "")

        # Act
        document = self.add(terminal)

        # Assert
        self.assertEqual(terminal.questions[1], "Corpus folder [specs]: ")
        self.assert_registered_field(document, "CORPUS", "specs")

    def test_should_not_ask_the_folder_the_corpus_option_names(self):
        # Arrange
        terminal = TerminalDouble("area")

        # Act
        document = self.add(terminal, corpus="atelier")

        # Assert
        self.assertEqual(terminal.questions, ["Corpus mode, control or area: "])
        self.assert_registered_field(document, "CORPUS", "atelier")

    def test_should_refuse_a_mode_the_terminal_answers_outside_the_two_modes(self):
        # Arrange
        terminal = TerminalDouble("elsewhere")

        # Act
        with self.assertRaises(UsageError) as refusal:
            self.add(terminal)

        # Assert
        self.assertEqual(str(refusal.exception), "elsewhere is not a corpus mode: --corpus-mode control|area")

    def test_should_install_the_template_in_the_area_on_a_branch(self):
        # Act
        document = self.add(corpus_mode="area")

        # Assert
        self.assertEqual(
            document["installed_corpus"],
            {
                "branch": "brigade/init-corpus",
                "pull_request": None,
                "merge_command": f"git -C {self.repository} merge brigade/init-corpus",
            },
        )

    def test_should_not_install_an_area_already_holding_its_schema(self):
        # Arrange
        self.answers[("git", "ls-files")] = ProcessAnswer(stdout="specs/tasks.awawa\0brigade/_schema.awawa\0")
        self.answers[("git", "cat-file")] = ProcessAnswer(stdout=render_area_schema())

        # Act
        document = self.add(corpus_mode="area")

        # Assert
        self.assertIsNone(document["installed_corpus"])

    def test_should_refuse_an_area_on_the_corpus_the_project_tracks(self):
        for case, tracked, schema, corpus in [
            ("its schema in the folder", "specs/_schema.awawa\0specs/tasks.awawa\0", "SCHEMA TASK\n", "specs"),
            ("no schema in the folder", "specs/tasks.awawa\0", "", "specs"),
            ("its corpus nested in the folder", "docs/specs/tasks.awawa\0", "", "docs"),
            ("the root of the repository", "specs/tasks.awawa\0", "", "."),
        ]:
            with self.subTest(case=case):
                # Arrange
                self.answers[("git", "ls-files")] = ProcessAnswer(stdout=tracked)
                self.answers[("git", "cat-file")] = ProcessAnswer(stdout=schema)

                # Act
                with self.assertRaises(UsageError) as raised:
                    self.add(corpus_mode="area", corpus=corpus)

                # Assert
                self.assertIn("a corpus that is not brigade's", str(raised.exception))
                self.assertIn("--corpus", str(raised.exception))

    def test_should_accept_an_area_installed_by_an_earlier_brigade(self):
        # Arrange
        self.answers[("git", "ls-files")] = ProcessAnswer(stdout="specs/tasks.awawa\0brigade/_schema.awawa\0")
        self.answers[("git", "cat-file")] = ProcessAnswer(
            stdout="SCHEMA MILESTONE\n\nSCHEMA TASK\n\tFIELD SPEC string\n\t\tFIELD IMPL string\n\n"
            "SCHEMA DECISION\n\nSCHEMA OPEN_QUESTION\n"
        )

        # Act
        document = self.add(corpus_mode="area")

        # Assert
        self.assert_registered_field(document, "MODE", "area")

    def test_should_accept_an_area_next_to_the_corpus_the_project_tracks(self):
        # Act
        document = self.add(corpus_mode="area", corpus="specs-of-brigade")

        # Assert
        self.assert_registered_field(document, "MODE", "area")


class ProjectAddWithoutATrackedCorpusTest(unittest.TestCase):
    def setUp(self):
        ProjectAddInitCorpusTest.setUp(self)

    def test_should_register_the_project_with_no_question_and_no_corpus_mode(self):
        # Act
        document = project_add(_create_request(self.repository), self.runtime)

        # Assert
        self.assertEqual(
            document["project"]["fields"],
            [
                {"name": "PATH", "value": str(self.repository)},
                {"name": "REMOTE", "value": "acme/app"},
                {"name": "MAIN", "value": "main"},
                {"name": "FORGE", "value": "none"},
                {"name": "STATUS", "value": "active"},
            ],
        )

    def test_should_refuse_a_corpus_mode_with_nothing_tracked_to_apply_it_to(self):
        for options in [{"corpus_mode": "area"}, {"corpus_mode": "control", "init_corpus": True}]:
            with self.subTest(options=options):
                # Act
                with self.assertRaises(UsageError) as refusal:
                    project_add(_create_request(self.repository, **options), self.runtime)

                # Assert
                self.assertEqual(
                    str(refusal.exception), f"--corpus-mode reads a corpus {self.repository} does not track"
                )


class ProjectAddForcedOnARegisteredProjectTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.repository = root / "app"
        self.repository.mkdir()
        self.answers = {
            ("git", "rev-parse", "--git-dir"): ProcessAnswer(stdout=".git\n"),
            ("git", "symbolic-ref"): ProcessAnswer(stdout="origin/main\n"),
            ("git", "remote", "get-url"): ProcessAnswer(stdout="https://github.com/acme/app.git\n"),
            ("git", "ls-files"): ProcessAnswer(),
            ("awawa", "status", "PROJECT"): ProcessAnswer(
                stdout=json.dumps({"entities": [{"type": "PROJECT", "name": "old"}]})
            ),
            ("awawa", "show", "@PROJECT.old"): ProcessAnswer(
                stdout=json.dumps(
                    {
                        "fields": [
                            {"name": "PATH", "atoms": [json.dumps(str(self.repository))]},
                            {"name": "MAIN", "atoms": ['"master"']},
                            {"name": "FORGE", "atoms": ['"none"']},
                            {"name": "SLOTS", "atoms": ["2"]},
                            {"name": "MERGE", "atoms": ["squash"]},
                            {"name": "STATUS", "atoms": ["paused"]},
                        ]
                    }
                )
            ),
            ("awawa", "fmt"): ProcessAnswer(),
            ("awawa", "lint"): ProcessAnswer(),
            ("git", "add"): ProcessAnswer(),
            ("git", "diff"): ProcessAnswer(exit_code=1),
            ("git", "commit"): ProcessAnswer(),
        }
        self.paths = create_test_paths(root)
        self.paths.config_root.mkdir(parents=True)
        self.paths.schema_file.write_text("SCHEMA PROJECT\n")
        self.paths.configuration_file.write_text("")
        self.registry = self.paths.config_root / "projects.awawa"
        self.registry.write_text(
            f'PROJECT old\n\tPATH "{self.repository}"\n\tMAIN "master"\n\tFORGE "none"\n'
            "\tSLOTS 2\n\tMERGE squash\n\tSTATUS paused\n"
        )

    def add(self, terminal: TerminalDouble, fallback=refuse_process, **options) -> dict:
        runtime = create_test_runtime(
            self.paths, run_process=ScriptedProcessRunner(self.answers, fallback).run, ask_on_terminal=terminal.ask
        )
        return project_add(_create_request(self.repository, force=True, **options), runtime)

    def test_should_keep_the_settings_and_the_status_under_the_name_given_when_no_terminal_answers(self):
        # Arrange
        no_terminal = TerminalDouble(None)

        # Act
        self.add(no_terminal, name="tidepool")

        # Assert
        self.assertEqual(
            self.registry.read_text(),
            f'PROJECT tidepool\n\tPATH "{self.repository}"\n\tREMOTE "acme/app"\n\tMAIN "main"\n\tFORGE "github"\n'
            "\tSLOTS 2\n\tMERGE squash\n\tSTATUS paused\n",
        )

    def test_should_keep_the_whole_value_of_a_setting_written_by_hand_in_another_layout(self):
        # Arrange
        canonical_text = self.registry.read_text()
        self.registry.write_text(canonical_text.replace("\t", "  "))
        del self.answers["awawa", "fmt"]
        no_terminal = TerminalDouble(None)

        def write_canonical_text(request: ProcessRequest) -> ProcessRecord:
            file = Path(request.argv[2])
            file.write_text(file.read_text().replace("  ", "\t"))
            return answer(request, "")

        # Act
        self.add(no_terminal, fallback=write_canonical_text)

        # Assert
        self.assertEqual(
            self.registry.read_text(),
            f'PROJECT app\n\tPATH "{self.repository}"\n\tREMOTE "acme/app"\n\tMAIN "main"\n\tFORGE "github"\n'
            "\tSLOTS 2\n\tMERGE squash\n\tSTATUS paused\n",
        )

    def test_should_ask_nothing_and_keep_every_setting_when_the_yes_option_answers(self):
        # Arrange
        terminal = TerminalDouble()

        # Act
        document = self.add(terminal, yes=True)

        # Assert
        self.assertEqual(terminal.questions, [])
        self.assertEqual(document["removed"], [])

    def test_should_name_every_field_as_written_and_each_entry_removed(self):
        # Arrange
        terminal = TerminalDouble("select", "2")

        # Act
        document = self.add(terminal, name="app")

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "action": "replaced",
                "project": {
                    "name": "app",
                    "fields": [
                        {"name": "PATH", "value": str(self.repository)},
                        {"name": "REMOTE", "value": "acme/app"},
                        {"name": "MAIN", "value": "main"},
                        {"name": "FORGE", "value": "github"},
                        {"name": "MERGE", "value": "squash"},
                        {"name": "STATUS", "value": "paused"},
                    ],
                },
                "removed": [{"name": "SLOTS", "value": "2"}],
                "installed_corpus": None,
            },
        )

    def test_should_ask_before_installing_a_corpus_and_leave_the_registry_untouched_on_an_answer_refused(self):
        # Arrange
        terminal = TerminalDouble("elsewhere")
        registry_before = self.registry.read_text()

        # Act
        with self.assertRaises(UsageError) as refusal:
            self.add(terminal, init_corpus=True)

        # Assert
        self.assertEqual(str(refusal.exception), "'elsewhere' is not an answer: keep all, select or discard all")
        self.assertEqual(self.registry.read_text(), registry_before)


class ProjectAddWithYesOnATrackedCorpusTest(unittest.TestCase):
    def setUp(self):
        ProjectAddOnATrackedCorpusTest.setUp(self)

    def test_should_take_the_folder_proposed_without_asking(self):
        # Arrange
        terminal = TerminalDouble()

        # Act
        document = ProjectAddOnATrackedCorpusTest.add(self, terminal, corpus_mode="control", yes=True)

        # Assert
        self.assertEqual(terminal.questions, [])
        self.assertIn({"name": "CORPUS", "value": "specs"}, document["project"]["fields"])


class ProjectAddBeforeInitTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.runtime = create_test_runtime(create_test_paths(Path(self.root.name)))

    def test_should_refuse_without_the_operational_corpus(self):
        # Arrange
        request = _create_request(Path("/srv/app"))

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            project_add(request, self.runtime)

        # Assert
        self.assertEqual(str(refusal.exception), "the registry is missing; run brigade init first")
