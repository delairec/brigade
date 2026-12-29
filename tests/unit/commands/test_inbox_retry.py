import argparse
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from brigade.commands.inbox_retry import COMMAND, inbox_retry
from brigade.errors import BrigadeError
from brigade.inbox.record_signal import NewSignal, record_signal
from brigade.ledger.tick_action_retry_requested import TickActionRetryRequested
from brigade.tick.record_action_failure import record_action_failure
from brigade.tick.record_action_pass import record_action_pass
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events
from tests.unit.tick.fail_launch import LAUNCH_OF_S3, create_failure, fail_launch

NINE = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)
EARLIER = datetime(2026, 10, 19, 8, 50, tzinfo=UTC)
HOLD_ID = "288755d994941c4460636b0f76ba29576e1d08fd93121c51a8bc464f7c9b3cbd"
RETRY_OF_THE_HOLD = argparse.Namespace(id=HOLD_ID[:7])
DOCUMENT = {
    "schema_version": 1,
    "signal": HOLD_ID,
    "acted": "launch task on project shop, wave shop_w1, task S3, branch main",
    "changed": True,
}


class InboxRetryTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.runtime = create_test_runtime(self.paths, now=NINE)
        fail_launch(self.paths, EARLIER, EARLIER)
        record_action_failure(self.runtime, create_failure())

    def test_should_record_the_request_for_the_retry_of_the_action_the_signal_tells(self):
        # Act
        document = inbox_retry(RETRY_OF_THE_HOLD, self.runtime)

        # Assert
        self.assertEqual(document, DOCUMENT)
        self.assertEqual(
            list_recorded_events(self.paths.state_root)[-1], TickActionRetryRequested(**LAUNCH_OF_S3.to_document())
        )

    def test_should_change_nothing_for_a_retry_already_asked_for(self):
        # Arrange
        inbox_retry(RETRY_OF_THE_HOLD, self.runtime)
        recorded = list_recorded_events(self.paths.state_root)

        # Act
        document = inbox_retry(RETRY_OF_THE_HOLD, self.runtime)

        # Assert
        self.assertEqual(document, {**DOCUMENT, "changed": False})
        self.assertEqual(list_recorded_events(self.paths.state_root), recorded)

    def test_should_refuse_a_signal_that_tells_no_action_on_hold(self):
        # Arrange
        note = NewSignal(kind="note", project="oak", fingerprint="note:474fa40ae4db", evidence={"text": "fix"})
        record_signal(self.paths, NINE, note)
        record_action_pass(self.runtime, LAUNCH_OF_S3)
        rows = [
            ("ffffff", "no signal of the inbox has an id starting with ffffff"),
            ("a4a5f46", "the signal a4a5f46 is of the kind note: only a signal of the kind action_on_hold is retried"),
            (HOLD_ID[:7], f"the action of the signal {HOLD_ID[:7]} is on hold no more"),
        ]
        for identifier, expected_message in rows:
            with self.subTest(identifier):
                # Act
                with self.assertRaises(BrigadeError) as raised:
                    inbox_retry(argparse.Namespace(id=identifier), self.runtime)

                # Assert
                self.assertEqual(str(raised.exception), expected_message)


class InboxRetryTextTest(unittest.TestCase):
    def test_should_say_when_the_retry_comes_or_that_it_was_asked_for_already(self):
        # Arrange
        rows = [
            (
                True,
                "the retry to launch task on project shop, wave shop_w1, task S3, branch main comes at the next tick",
            ),
            (
                False,
                (
                    "the retry to launch task on project shop, wave shop_w1, task S3, branch main is already asked for,"
                    " it comes at the next tick"
                ),
            ),
        ]
        for changed, expected_text in rows:
            with self.subTest(changed=changed):
                # Act
                text = COMMAND.render_text({**DOCUMENT, "changed": changed})

                # Assert
                self.assertEqual(text, expected_text)
