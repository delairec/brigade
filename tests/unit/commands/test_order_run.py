import argparse
import contextlib
import dataclasses
import functools
import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from brigade.commands.order_run import COMMAND, order_run
from brigade.errors import BrigadeError
from brigade.inbox.read_inbox import Signal, read_inbox
from brigade.ledger.append_event import append_event
from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.order_done import OrderDone
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.read_ledger import read_ledger
from brigade.ledger.step_done import StepDone
from brigade.orders.convert_order import Order
from brigade.orders.park_order import park_order
from brigade.orders.start_order_run import start_order_run
from brigade.system.resolve_plugin import resolve_plugin
from tests.unit.commands.command_runtime import create_machine_double, write_operational_corpus
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime
from tests.unit.plugin_double import PluginDouble
from tests.unit.recipes.checkout_answers import create_checkout_answers
from tests.unit.recording_process_runner import ProcessAnswer, RecordingProcessRunner
from tests.unit.registry_answers import create_registry_answers
from tests.unit.select_argvs_run_in import select_argvs_run_in
from tests.value_matchers import PatternMatcher

NO_PLUGIN_SOURCES = None
PARKED_RUN = "20261018T090000Z-aaaaaa"
STUDY_RUN = "20261019T090000Z-e10d04"
NO_OUTPUT = {}
AWAWA_REFUSING_A_REPORT_NAME = {
    ("awawa", "show", "@ORDER.milestone-report"): ProcessAnswer(
        stderr="awawa show: `@ORDER.milestone-report` is not a target; expected @TYPE.Name or TYPE\n", exit_code=2
    )
}
USAGE_REPORT = (
    'schema_version = 1\nname = "usage-report"\ndescription = "the usage report of a pull request"\n'
    'params = ["pull_request"]\nmax_wall = 30\n'
    '[[steps]]\nkind = "command"\nargv = ["make", "collect", "PR={pull_request}"]\n'
    '[[steps]]\nkind = "command"\nargv = ["make", "report", "{project}"]\n'
)
NIGHTLY = ProcessAnswer(
    stdout=json.dumps(
        {
            "fields": [
                {"name": "RECIPE", "atoms": ['"usage-report"']},
                {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
                {"name": "PARAM", "atoms": ['"pull_request=12"']},
                {"name": "STATUS", "atoms": ['"active"']},
            ]
        }
    )
)
GATED = (
    'schema_version = 1\nname = "gated"\ndescription = "a gate before the report"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "gate"\npreflight = "quiet"\n'
)
QUIET = 'schema_version = 1\nname = "quiet"\ndescription = "no collector and no check"\ncollectors = []\nchecks = []\n'
GATED_ORDER = ProcessAnswer(
    stdout=json.dumps(
        {
            "fields": [
                {"name": "RECIPE", "atoms": ['"gated"']},
                {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
                {"name": "STATUS", "atoms": ['"active"']},
            ]
        }
    )
)
COLLECTED = (
    'schema_version = 1\nname = "collected"\ndescription = "the open issues"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "collect"\ncollector = "open-issues"\n'
)
JUDGED = (
    'schema_version = 1\nname = "judged"\ndescription = "a judged triage"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "judge"\nslot = "report"\nprocedure = "pr-usage-report"\nanswer = "ANSWER"\n'
)
DEPLOY = (
    'schema_version = 1\nname = "deploy"\ndescription = "a step no order runs"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "op"\nop = "merge"\n'
)
UNDECLARED = (
    'schema_version = 1\nname = "undeclared"\ndescription = "a param no order fills"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "command"\nargv = ["make", "{foo}"]\n'
)
KEPT = (
    'schema_version = 1\nname = "kept"\ndescription = "the open issues, kept"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "collect"\ncollector = "open-issues"\n'
    '[[steps]]\nkind = "output"\noutput = "inbox"\n'
)
KEPT_ORDER = ProcessAnswer(
    stdout=json.dumps(
        {
            "fields": [
                {"name": "RECIPE", "atoms": ['"kept"']},
                {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
                {"name": "OUTPUT", "atoms": ['"entity:RESULT"']},
                {"name": "STATUS", "atoms": ['"active"']},
            ]
        }
    )
)
OPEN_ISSUES = {
    "schema_version": 1,
    "collector": "open-issues",
    "collected_at": "2026-10-19T09:00:00Z",
    "cache": False,
    "summary": {"open": 2},
    "items": [],
}


def create_order_answer(recipe: str) -> ProcessAnswer:
    return ProcessAnswer(
        stdout=json.dumps(
            {
                "fields": [
                    {"name": "RECIPE", "atoms": [f'"{recipe}"']},
                    {"name": "PROJECT", "atoms": ['"@PROJECT.shop"']},
                    {"name": "STATUS", "atoms": ['"active"']},
                ]
            }
        )
    )


NEW_RUN = PatternMatcher("20261019T090000Z-[0-9a-f]{6}")
NIGHTLY_ORDER = Order(
    name="nightly",
    recipe="usage-report",
    project="shop",
    text=None,
    params=("pull_request=12",),
    every=None,
    output=None,
    status="active",
)


class OrderRunTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        write_operational_corpus(root)
        self.paths = create_test_paths(root)
        (self.paths.config_root / "recipes").mkdir()
        (self.paths.config_root / "recipes" / "usage-report.toml").write_text(USAGE_REPORT, encoding="utf-8")
        (self.paths.config_root / "recipes" / "gated.toml").write_text(GATED, encoding="utf-8")
        (self.paths.config_root / "recipes" / "collected.toml").write_text(COLLECTED, encoding="utf-8")
        (self.paths.config_root / "recipes" / "judged.toml").write_text(JUDGED, encoding="utf-8")
        (self.paths.config_root / "recipes" / "deploy.toml").write_text(DEPLOY, encoding="utf-8")
        (self.paths.config_root / "recipes" / "kept.toml").write_text(KEPT, encoding="utf-8")
        (self.paths.config_root / "recipes" / "undeclared.toml").write_text(UNDECLARED, encoding="utf-8")
        (self.paths.config_root / "preflights").mkdir()
        (self.paths.config_root / "preflights" / "quiet.toml").write_text(QUIET, encoding="utf-8")
        self.shop = root / "shop"
        self.shop.mkdir()
        self.enterContext(contextlib.chdir(self.shop))
        collector = self.shop / ".brigade" / "collectors" / "open-issues"
        collector.parent.mkdir(parents=True)
        collector.write_text("#!/bin/sh\n", encoding="utf-8")
        collector.chmod(0o755)
        config = str(self.paths.config_root)
        self.runner = RecordingProcessRunner(
            {
                **create_registry_answers(self.paths.config_root, {"shop": {"PATH": str(self.shop), "MODE": "none"}}),
                **create_checkout_answers(self.shop, self.shop),
                ("awawa", "show", "@ORDER.nightly", "--json", config): NIGHTLY,
                ("awawa", "show", "@ORDER.gated", "--json", config): GATED_ORDER,
                ("awawa", "show", "@ORDER.collected", "--json", config): create_order_answer("collected"),
                ("awawa", "show", "@ORDER.judged", "--json", config): create_order_answer("judged"),
                ("awawa", "show", "@ORDER.deploy", "--json", config): create_order_answer("deploy"),
                ("awawa", "show", "@ORDER.undeclared", "--json", config): create_order_answer("undeclared"),
                ("awawa", "show", "@ORDER.kept", "--json", config): KEPT_ORDER,
                (str(collector),): ProcessAnswer(stdout=json.dumps(OPEN_ISSUES)),
            }
        )
        self.runtime = create_test_runtime(
            self.paths,
            run_process=self.runner,
            resolve_plugin=functools.partial(resolve_plugin, sources=NO_PLUGIN_SOURCES),
        )

    def test_should_run_the_steps_of_the_recipe_of_the_order_in_its_project(self):
        # Act
        document = order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "order": "nightly", "run": NEW_RUN, "state": "done"})
        self.assertEqual(
            select_argvs_run_in(self.runner.requests, str(self.shop)),
            [("make", "collect", "PR=12"), ("make", "report", "shop")],
        )

    def test_should_run_the_run_the_tick_started_without_starting_another(self):
        # Arrange
        start_order_run(self.runtime, NIGHTLY_ORDER, tomllib.loads(USAGE_REPORT), "20261019T085500Z-cccccc")

        # Act
        document = order_run(argparse.Namespace(name="nightly", run_id="20261019T085500Z-cccccc"), self.runtime)

        # Assert
        self.assertEqual(
            document, {"schema_version": 1, "order": "nightly", "run": "20261019T085500Z-cccccc", "state": "done"}
        )
        self.assertEqual(
            read_ledger(self.paths.state_root).entries,
            (
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=OrderStarted(
                        project="shop", kind="usage-report", order="nightly", run="20261019T085500Z-cccccc"
                    ),
                ),
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=StepDone(kind="usage-report", run="20261019T085500Z-cccccc", step="1-command"),
                ),
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=StepDone(kind="usage-report", run="20261019T085500Z-cccccc", step="2-command"),
                ),
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=OrderDone(
                        project="shop", kind="usage-report", order="nightly", run="20261019T085500Z-cccccc"
                    ),
                ),
            ),
        )

    def test_should_record_the_run_of_the_order_under_the_name_of_its_recipe(self):
        # Act
        order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            read_ledger(self.paths.state_root).entries,
            (
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=OrderStarted(project="shop", kind="usage-report", order="nightly", run=NEW_RUN),
                ),
                LedgerEntry(instant=FIXED_NOW, event=StepDone(kind="usage-report", run=NEW_RUN, step="1-command")),
                LedgerEntry(instant=FIXED_NOW, event=StepDone(kind="usage-report", run=NEW_RUN, step="2-command")),
                LedgerEntry(
                    instant=FIXED_NOW,
                    event=OrderDone(project="shop", kind="usage-report", order="nightly", run=NEW_RUN),
                ),
            ),
        )

    def _park_after_its_first_step(self, recipe: dict) -> None:
        start_order_run(self.runtime, NIGHTLY_ORDER, recipe, PARKED_RUN)
        append_event(self.paths, FIXED_NOW, StepDone(kind="usage-report", run=PARKED_RUN, step="1-command"))
        append_event(
            self.paths,
            FIXED_NOW,
            OrderParked(
                project="shop", kind="usage-report", order="nightly", run=PARKED_RUN, step="2-command", reason="red"
            ),
        )
        steps = self.paths.state_root / "runs" / PARKED_RUN / "steps"
        steps.mkdir(parents=True)
        (steps / "1-command.json").write_text("{}", encoding="utf-8")

    def test_should_resume_a_parked_order_at_its_first_undone_step(self):
        # Arrange
        self._park_after_its_first_step(tomllib.loads(USAGE_REPORT))

        # Act
        document = order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "order": "nightly", "run": PARKED_RUN, "state": "done"})
        self.assertEqual(select_argvs_run_in(self.runner.requests, str(self.shop)), [("make", "report", "shop")])

    def test_should_resume_a_parked_order_with_the_recipe_its_run_recorded(self):
        # Arrange
        recorded = tomllib.loads(USAGE_REPORT)
        recorded["steps"][1]["argv"] = ["make", "summary", "{project}"]
        self._park_after_its_first_step(recorded)

        # Act
        order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(select_argvs_run_in(self.runner.requests, str(self.shop)), [("make", "summary", "shop")])

    def test_should_dismiss_the_signal_of_a_refused_recipe_once_a_run_starts_on_its_correction(self):
        # Arrange
        park_order(
            self.runtime,
            OrderParked(
                project="shop", kind="usage-report", order="nightly", run=None, step=None, reason="schema: refused"
            ),
        )

        # Act
        order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        (signal,) = read_inbox(self.paths.state_root, FIXED_NOW)
        self.assertEqual(signal.status, "dismissed")

    def test_should_refuse_a_new_run_of_a_recipe_the_lint_refuses_and_record_nothing(self):
        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_run(argparse.Namespace(name="deploy", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "brigade recipe lint refuses the recipe deploy: "
            "schema: steps[0].kind is 'op', not one of collect, command, gate, judge, output",
        )
        self.assertEqual(read_ledger(self.paths.state_root).entries, ())

    def test_should_refuse_a_new_run_of_a_recipe_naming_a_param_it_does_not_declare(self):
        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_run(argparse.Namespace(name="undeclared", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "brigade recipe lint refuses the recipe undeclared: steps[0]: {foo} names no param of the recipe",
        )
        self.assertEqual(read_ledger(self.paths.state_root).entries, ())

    def test_should_refuse_a_parked_run_whose_own_recipe_names_a_param_it_does_not_declare(self):
        # Arrange
        recorded = tomllib.loads(USAGE_REPORT)
        recorded["steps"][1]["argv"] = ["make", "{foo}"]
        self._park_after_its_first_step(recorded)

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertIn(" holds it: steps[1]: {foo} names no param of the recipe;", str(refusal.exception))

    def test_should_park_at_its_step_the_run_its_launcher_checked_when_a_name_resolves_no_more(self):
        # Arrange
        order = dataclasses.replace(NIGHTLY_ORDER, name="collected", recipe="collected", params=())
        start_order_run(self.runtime, order, tomllib.loads(COLLECTED), "20261019T085500Z-cccccc")
        (self.shop / ".brigade" / "collectors" / "open-issues").unlink()

        # Act
        document = order_run(argparse.Namespace(name="collected", run_id="20261019T085500Z-cccccc"), self.runtime)

        # Assert
        self.assertEqual(document["state"], "parked")
        self.assertEqual(document["step"], "1-collect")

    def test_should_refuse_a_parked_run_whose_own_recipe_the_lint_refuses_and_record_nothing(self):
        # Arrange
        recorded = tomllib.loads(USAGE_REPORT)
        recorded["steps"][1] = {"kind": "op", "op": "merge"}
        self._park_after_its_first_step(recorded)
        events_of_the_parked_run = 3

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "brigade recipe lint refuses the recipe usage-report, as run 20261018T090000Z-aaaaaa of @ORDER.nightly"
            " holds it: schema: steps[1].kind is 'op', not one of collect, command, gate, judge, output;"
            " run brigade order cancel nightly, then brigade order new usage-report",
        )
        self.assertEqual(len(read_ledger(self.paths.state_root).entries), events_of_the_parked_run)

    def test_should_resume_a_run_whose_own_recipe_is_accepted_while_the_recipe_of_today_is_refused(self):
        # Arrange
        self._park_after_its_first_step(tomllib.loads(USAGE_REPORT))
        (self.paths.config_root / "recipes" / "usage-report.toml").write_text(
            DEPLOY.replace("deploy", "usage-report"), encoding="utf-8"
        )

        # Act
        document = order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "order": "nightly", "run": PARKED_RUN, "state": "done"})

    def test_should_start_a_new_run_when_a_study_of_the_same_name_parked(self):
        # Arrange
        append_event(self.paths, FIXED_NOW, OrderStarted(project="shop", kind="study", order="nightly", run=PARKED_RUN))
        append_event(
            self.paths,
            FIXED_NOW,
            OrderParked(project="shop", kind="study", order="nightly", run=PARKED_RUN, step="judge", reason="red"),
        )

        # Act
        document = order_run(argparse.Namespace(name="nightly", run_id=None), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "order": "nightly", "run": NEW_RUN, "state": "done"})

    def test_should_run_the_preflight_a_gate_step_names(self):
        # Act
        document = order_run(argparse.Namespace(name="gated", run_id=None), self.runtime)

        # Assert
        self.assertEqual(document, {"schema_version": 1, "order": "gated", "run": NEW_RUN, "state": "done"})

    def test_should_keep_the_document_of_the_collector_a_collect_step_names(self):
        # Act
        document = order_run(argparse.Namespace(name="collected", run_id=None), self.runtime)

        # Assert
        step_file = self.paths.state_root / "runs" / document["run"] / "steps" / "1-collect.json"
        self.assertEqual(
            json.loads(step_file.read_text(encoding="utf-8")),
            {
                "collector": "open-issues",
                "summary": {"open": 2},
                "collection": str(
                    self.paths.state_root
                    / "runs"
                    / document["run"]
                    / "collectors/1/collect/open-issues/collection.json"
                ),
            },
        )

    def test_should_park_the_order_on_a_judging_run_that_cannot_start(self):
        # Act
        document = order_run(argparse.Namespace(name="judged", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            document,
            {
                "schema_version": 1,
                "order": "judged",
                "run": NEW_RUN,
                "state": "parked",
                "step": "1-judge",
                "reason": f"no configuration at {self.paths.config_root / 'config.toml'}; run brigade init",
            },
        )

    def test_should_signal_the_parked_order_in_the_inbox(self):
        # Act
        order_run(argparse.Namespace(name="judged", run_id=None), self.runtime)

        # Assert
        self.assertEqual(
            read_inbox(self.paths.state_root, FIXED_NOW),
            (
                Signal(
                    id=PatternMatcher("[0-9a-f]{64}"),
                    fingerprint=PatternMatcher("order_parked:judged:20261019T090000Z-[0-9a-f]{6}"),
                    kind="order_parked",
                    project="shop",
                    count=1,
                    age_s=0,
                    status="new",
                    evidence={
                        "order": "judged",
                        "recipe": "judged",
                        "run": NEW_RUN,
                        "step": "1-judge",
                        "reason": f"no configuration at {self.paths.config_root / 'config.toml'}; run brigade init",
                    },
                ),
            ),
        )

    def test_should_keep_the_result_of_the_order_and_hand_it_to_the_output_the_order_names(self):
        # Act
        document = order_run(argparse.Namespace(name="kept", run_id=None), self.runtime)

        # Assert
        run_directory = self.paths.state_root / "runs" / document["run"]
        step_file = run_directory / "steps" / "2-output.json"
        self.assertEqual(
            json.loads(step_file.read_text(encoding="utf-8")),
            {"output": "entity:RESULT", "answer": str(run_directory / "answer.awawa")},
        )
        self.assertIn(("git", "add", "--", "results.awawa"), self.runner.list_argvs())


class OrderRunTextTest(unittest.TestCase):
    def test_should_print_the_outcome_of_the_run_and_exit_on_it(self):
        # Arrange
        rows = [
            (
                "a run done",
                {"schema_version": 1, "order": "nightly", "run": PARKED_RUN, "state": "done"},
                "@ORDER.nightly run 20261018T090000Z-aaaaaa done",
                0,
            ),
            (
                "a run parked",
                {
                    "schema_version": 1,
                    "order": "nightly",
                    "run": PARKED_RUN,
                    "state": "parked",
                    "step": "2-gate",
                    "reason": "red",
                },
                "@ORDER.nightly run 20261018T090000Z-aaaaaa parked at 2-gate: red",
                1,
            ),
        ]
        for case, document, expected_text, expected_exit_code in rows:
            with self.subTest(case=case):
                # Act
                text = COMMAND.render_text(document)

                # Assert
                self.assertEqual(text, expected_text)
                self.assertEqual(COMMAND.decide_exit_code(document), expected_exit_code)


class OrderRunOfAStudyTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        write_operational_corpus(self.root)
        self.steps = self.root / "state" / "runs" / STUDY_RUN / "steps"
        self.steps.mkdir(parents=True)
        self.runtime = create_test_runtime(
            create_test_paths(self.root),
            run_process=create_machine_double(
                {"PROJECT": {"oak": (("PATH", "/srv/oak"),)}}, NO_OUTPUT, AWAWA_REFUSING_A_REPORT_NAME
            ),
            resolve_plugin=lambda kind, name, **places: PluginDouble(kind=kind, name=name),
        )

    def test_should_run_the_milestone_report_its_run_records_as_the_order_of_the_recipe_study(self):
        # Arrange
        (self.steps.parent / "order.json").write_text(
            '{"order": {"name": "milestone-report", "recipe": "study", "params": ["milestone={\\"project\\":'
            ' \\"oak\\", \\"milestone\\": \\"M6\\", \\"branch\\": \\"integration/hardening\\",'
            ' \\"waves\\": [\\"oak_w2\\"], \\"tasks\\": [\\"B17\\"]}"]}}',
            encoding="utf-8",
        )
        for step in ("1-collect", "2-collect", "3-collect", "4-collect", "5-judge", "6-output"):
            (self.steps / f"{step}.json").write_text("{}", encoding="utf-8")

        # Act
        ending = order_run(argparse.Namespace(name="milestone-report", run_id=STUDY_RUN), self.runtime)

        # Assert
        self.assertEqual(ending, {"schema_version": 1, "order": "milestone-report", "run": STUDY_RUN, "state": "done"})

    def test_should_run_a_study_whose_name_is_no_order_as_the_order_of_the_recipe_study(self):
        # Arrange
        (self.steps.parent / "order.json").write_text(
            '{"order": {"name": "mine_transcripts", "recipe": "study", "params": []}}', encoding="utf-8"
        )
        for step in ("1-collect", "2-judge", "3-output"):
            (self.steps / f"{step}.json").write_text("{}", encoding="utf-8")

        # Act
        ending = order_run(argparse.Namespace(name="mine_transcripts", run_id=STUDY_RUN), self.runtime)

        # Assert
        self.assertEqual(ending, {"schema_version": 1, "order": "mine_transcripts", "run": STUDY_RUN, "state": "done"})

    def test_should_resolve_a_name_that_is_no_order_as_a_study_of_the_operational_corpus(self):
        # Arrange
        request = argparse.Namespace(name="health", run_id=None)

        # Act
        with self.assertRaises(BrigadeError) as raised:
            order_run(request, self.runtime)

        # Assert
        self.assertEqual(str(raised.exception), "@STUDY.health is not defined in the registry")
