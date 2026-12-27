import os
import tempfile
import unittest
from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

from brigade.commands import order_cancel, order_pause, order_resume
from brigade.errors import BrigadeError
from brigade.ledger.append_event import append_event
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.order_started import OrderStarted
from brigade.ledger.read_ledger import read_ledger
from brigade.orders.convert_order import Order
from brigade.orders.start_order_run import start_order_run
from tests.unit.commands.command_runtime import write_operational_corpus
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime
from tests.unit.scripted_processes import ScriptedProcesses
from tests.unit.spawned_process_double import SpawnedProcessDouble

ACTIVE_ORDER = (("RECIPE", "nightly"), ("STATUS", "active"))
PARKED_RUN = "20261018T090000Z-aaaaaa"
NIGHTLY = Order(
    name="nightly", recipe="nightly", project=None, text=None, params=(), every=None, output=None, status="active"
)
NIGHTLY_RECIPE = {
    "schema_version": 1,
    "name": "nightly",
    "description": "the report of the night",
    "params": [],
    "max_wall": 30,
    "steps": [
        {"kind": "command", "argv": ["make", "collect"]},
        {"kind": "judge", "slot": "report", "procedure": "pr-usage-report", "answer": "RESULT"},
    ],
}
NIGHTLY_TOML = (
    'schema_version = 1\nname = "nightly"\ndescription = "the report of the night"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "command"\nargv = ["make", "collect"]\n'
)
REFUSED_NIGHTLY_TOML = (
    'schema_version = 1\nname = "nightly"\ndescription = "a step no order runs"\nparams = []\nmax_wall = 30\n'
    '[[steps]]\nkind = "op"\nop = "merge"\n'
)
NO_REPOSITORY = 128


def answer_a_directory_outside_a_project(processes: ScriptedProcesses, config_root: Path) -> None:
    processes.answer_entities(config_root, "PROJECT", {})
    processes.answer(("git", "rev-parse", "--git-dir"), exit_code=NO_REPOSITORY)


def write_recipe_of_the_machine(config_root: Path, recipe: str) -> None:
    (config_root / "recipes").mkdir(exist_ok=True)
    (config_root / "recipes" / "nightly.toml").write_text(recipe, encoding="utf-8")


class OrderStatusTextTest(unittest.TestCase):
    def test_should_say_whether_the_status_of_the_order_changed(self):
        # Arrange
        rows = [
            ("an order paused", order_pause.COMMAND, "paused", True, "paused @ORDER.nightly"),
            ("an order already paused", order_pause.COMMAND, "paused", False, "@ORDER.nightly is already paused"),
            ("an order cancelled", order_cancel.COMMAND, "archived", True, "cancelled @ORDER.nightly"),
            (
                "an order already cancelled",
                order_cancel.COMMAND,
                "archived",
                False,
                "@ORDER.nightly is already archived",
            ),
            ("an order resumed", order_resume.COMMAND, "active", True, "resumed @ORDER.nightly"),
            ("an order already active", order_resume.COMMAND, "active", False, "@ORDER.nightly is already active"),
        ]
        for case, command, status, changed, expected_text in rows:
            with self.subTest(case=case):
                # Act
                text = command.render_text(
                    {"schema_version": 1, "order": "nightly", "status": status, "changed": changed, "run": None}
                )

                # Assert
                self.assertEqual(text, expected_text)


class OrderStatusTest(unittest.TestCase):
    def test_should_set_the_order_in_the_status_its_command_names(self):
        # Arrange
        rows = [
            ("pause", order_pause.COMMAND, "brigade order pause: nightly", "paused", True, {}),
            ("cancel", order_cancel.COMMAND, "brigade order cancel: nightly", "archived", True, {}),
            ("resume", order_resume.COMMAND, "brigade order resume: nightly", "active", False, {"run": None}),
        ]
        for case, command, message, expected_status, expected_change, expected_run in rows:
            with self.subTest(case=case):
                directory = tempfile.TemporaryDirectory()
                self.addCleanup(directory.cleanup)
                processes = ScriptedProcesses()
                write_operational_corpus(Path(directory.name))
                runtime = create_test_runtime(create_test_paths(Path(directory.name)), run_process=processes)
                config_root = runtime.paths.config_root
                (config_root / "orders.awawa").write_text(
                    'ORDER nightly\n\tRECIPE "nightly"\n\tSTATUS active\n', encoding="utf-8"
                )
                processes.answer_entity(config_root, "ORDER", "nightly", ACTIVE_ORDER)
                processes.answer_corpus_change(config_root, ("orders.awawa",), message)
                answer_a_directory_outside_a_project(processes, config_root)
                write_recipe_of_the_machine(config_root, NIGHTLY_TOML)

                # Act
                document = command.run(Namespace(name="nightly"), runtime)

                # Assert
                self.assertEqual(
                    document,
                    {
                        "schema_version": 1,
                        "order": "nightly",
                        "status": expected_status,
                        "changed": expected_change,
                        **expected_run,
                    },
                )


class OrderResumeOfAParkedOrderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.processes = processes = ScriptedProcesses()
        write_operational_corpus(Path(directory.name))
        self.spawned = []
        self.runtime = create_test_runtime(
            create_test_paths(Path(directory.name)), run_process=processes, spawn_process=self.spawn
        )
        self.config_root = self.runtime.paths.config_root
        (self.config_root / "orders.awawa").write_text(
            'ORDER nightly\n\tRECIPE "nightly"\n\tSTATUS active\n', encoding="utf-8"
        )
        processes.answer_entity(self.config_root, "ORDER", "nightly", ACTIVE_ORDER)
        processes.answer_corpus_change(self.config_root, ("orders.awawa",), "brigade order resume: nightly")
        answer_a_directory_outside_a_project(processes, self.config_root)
        write_recipe_of_the_machine(self.config_root, NIGHTLY_TOML)
        self.order_record = self.runtime.paths.state_root / "runs" / PARKED_RUN / "order.json"

    def spawn(self, request):
        self.spawned.append((request.argv[2:], request.cwd))
        return SpawnedProcessDouble(pid=os.getpid())

    def _park(self, recipe: dict = NIGHTLY_RECIPE) -> None:
        start_order_run(self.runtime, NIGHTLY, recipe, PARKED_RUN)
        os.utime(self.order_record, (0, 0))
        append_event(
            self.runtime.paths,
            FIXED_NOW,
            OrderParked(project=None, kind="nightly", order="nightly", run=PARKED_RUN, step="2-judge", reason="red"),
        )

    def test_should_relaunch_the_parked_run_of_the_order_at_its_first_undone_step(self):
        # Arrange
        self._park()

        # Act
        document = order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(document["run"], PARKED_RUN)
        self.assertEqual(self.spawned, [(("order", "run", "nightly", "--run-id", PARKED_RUN), str(self.config_root))])

    def test_should_record_the_parked_run_started_again_so_that_the_order_is_no_longer_parked(self):
        # Arrange
        self._park()

        # Act
        order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(
            read_ledger(self.runtime.paths.state_root).entries[-1].event,
            OrderStarted(project=None, kind="nightly", order="nightly", run=PARKED_RUN),
        )

    def test_should_count_the_max_wall_of_the_relaunched_run_from_its_resume(self):
        # Arrange
        self._park()

        # Act
        order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(datetime.fromtimestamp(self.order_record.stat().st_mtime, UTC), FIXED_NOW)

    def test_should_launch_no_run_for_an_order_that_is_not_parked(self):
        # Act
        order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(self.spawned, [])

    def test_should_leave_paused_an_order_whose_recipe_the_lint_refuses(self):
        # Arrange
        write_recipe_of_the_machine(self.config_root, REFUSED_NIGHTLY_TOML)
        paused = 'ORDER nightly\n\tRECIPE "nightly"\n\tSTATUS paused\n'
        (self.config_root / "orders.awawa").write_text(paused, encoding="utf-8")
        self.processes.answer_entity(
            self.config_root, "ORDER", "nightly", (("RECIPE", "nightly"), ("STATUS", "paused"))
        )

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "brigade recipe lint refuses the recipe nightly: "
            "schema: steps[0].kind is 'op', not one of collect, command, gate, judge, output",
        )
        self.assertEqual((self.config_root / "orders.awawa").read_text(encoding="utf-8"), paused)

    def test_should_leave_parked_a_run_whose_own_recipe_the_lint_refuses_and_name_the_way_out(self):
        # Arrange
        self._park({**NIGHTLY_RECIPE, "steps": [NIGHTLY_RECIPE["steps"][0], {"kind": "op", "op": "merge"}]})
        paused = 'ORDER nightly\n\tRECIPE "nightly"\n\tSTATUS paused\n'
        (self.config_root / "orders.awawa").write_text(paused, encoding="utf-8")
        self.processes.answer_entity(
            self.config_root, "ORDER", "nightly", (("RECIPE", "nightly"), ("STATUS", "paused"))
        )

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(
            str(refusal.exception),
            "brigade recipe lint refuses the recipe nightly, as run 20261018T090000Z-aaaaaa of @ORDER.nightly"
            " holds it: schema: steps[1].kind is 'op', not one of collect, command, gate, judge, output;"
            " run brigade order cancel nightly, then brigade order new nightly",
        )
        self.assertEqual((self.config_root / "orders.awawa").read_text(encoding="utf-8"), paused)
        self.assertIsInstance(read_ledger(self.runtime.paths.state_root).entries[-1].event, OrderParked)
        self.assertEqual(self.spawned, [])

    def test_should_relaunch_a_run_whose_own_recipe_is_accepted_while_the_recipe_of_today_is_refused(self):
        # Arrange
        self._park()
        write_recipe_of_the_machine(self.config_root, REFUSED_NIGHTLY_TOML)

        # Act
        document = order_resume.COMMAND.run(Namespace(name="nightly"), self.runtime)

        # Assert
        self.assertEqual(document["run"], PARKED_RUN)

    def test_should_say_which_parked_run_it_relaunched(self):
        # Arrange
        rows = [
            ("a paused order resumed", True, "resumed @ORDER.nightly; run 20261018T090000Z-aaaaaa relaunched"),
            (
                "an active order parked",
                False,
                "@ORDER.nightly is already active; run 20261018T090000Z-aaaaaa relaunched",
            ),
        ]
        for case, changed, expected_text in rows:
            with self.subTest(case=case):
                # Act
                text = order_resume.COMMAND.render_text(
                    {"schema_version": 1, "order": "nightly", "status": "active", "changed": changed, "run": PARKED_RUN}
                )

                # Assert
                self.assertEqual(text, expected_text)
