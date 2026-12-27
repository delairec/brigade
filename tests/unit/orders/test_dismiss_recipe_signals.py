import tempfile
import unittest
from pathlib import Path

from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.inbox_dismissed import InboxDismissed
from brigade.ledger.order_parked import OrderParked
from brigade.ledger.read_ledger import read_ledger
from brigade.orders.dismiss_recipe_signals import dismiss_recipe_signals
from brigade.orders.park_order import park_order
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import FIXED_NOW, create_test_runtime

SIGNAL_OF_THE_REFUSED_RECIPE = "order_parked:nightly:20261019T090000Z"


def create_parking(order: str, run: str | None = None) -> OrderParked:
    return OrderParked(project="shop", kind="usage-report", order=order, run=run, step=None, reason="schema: refused")


class DismissRecipeSignalsTest(unittest.TestCase):
    def setUp(self):
        self.runtime = create_test_runtime(create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory()))))

    def test_should_dismiss_the_signal_of_the_refused_recipe_of_the_order_once(self):
        # Arrange
        park_order(self.runtime, create_parking("nightly"))

        # Act
        dismiss_recipe_signals(self.runtime, "nightly")
        dismiss_recipe_signals(self.runtime, "nightly")

        # Assert
        _, _, *dismissals = read_ledger(self.runtime.paths.state_root).entries
        self.assertEqual(len(dismissals), 1)
        self.assertEqual(
            dismissals[0].event,
            InboxDismissed(fingerprint=SIGNAL_OF_THE_REFUSED_RECIPE, kind="order_parked", project="shop"),
        )

    def test_should_leave_the_signal_of_another_order(self):
        # Arrange
        park_order(self.runtime, create_parking("hourly"))

        # Act
        dismiss_recipe_signals(self.runtime, "nightly")

        # Assert
        self.assertEqual(len(read_ledger(self.runtime.paths.state_root).entries), 2)

    def test_should_leave_the_signal_of_the_order_parked_at_a_step_of_a_run(self):
        # Arrange
        park_order(self.runtime, create_parking("nightly", run="20261019T080000Z-aaaaaa"))

        # Act
        dismiss_recipe_signals(self.runtime, "nightly")

        # Assert
        self.assertEqual(len(read_ledger(self.runtime.paths.state_root).entries), 2)

    def test_should_leave_a_signal_of_another_kind(self):
        # Arrange
        note = NewSignal(kind="note", project="shop", fingerprint="note:1", evidence={"text": "a slow night"})
        record_signal(self.runtime.paths, FIXED_NOW, note)

        # Act
        dismiss_recipe_signals(self.runtime, "nightly")

        # Assert
        self.assertEqual(len(read_ledger(self.runtime.paths.state_root).entries), 1)
