import tempfile
import unittest
from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

from brigade.commands.notice_dismiss import COMMAND
from brigade.errors import BrigadeError
from brigade.ledger.append_event import append_event
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted
from tests.unit.create_test_paths import create_test_paths
from tests.unit.create_test_runtime import create_test_runtime
from tests.unit.list_recorded_events import list_recorded_events

STARTED = datetime(2026, 12, 27, 11, 0, tzinfo=UTC)
PARKED = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
RESUMED = datetime(2026, 12, 27, 14, 15, tzinfo=UTC)
PARKED_AGAIN = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
RESUMED_AGAIN = datetime(2026, 12, 28, 9, 10, tzinfo=UTC)


class NoticeDismissTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = create_test_paths(Path(directory.name))
        for wave in ("shop_w1", "cafe_w1"):
            append_event(self.paths, STARTED, WaveStarted(wave=wave, project="shop", branch="main", tasks=("S1",)))
            append_event(self.paths, PARKED, WaveParked(wave=wave, reason="forge_account"))
            append_event(self.paths, RESUMED, WaveResumed(wave=wave, reason="forge_account", by_tick=True))

    def test_should_record_the_notice_dismissed_and_name_every_wave_it_held(self):
        # Act
        document = COMMAND.run(Namespace(notice="20261227T141500Z"), create_test_runtime(self.paths))

        # Assert
        self.assertEqual(document, {"schema_version": 1, "notice": "20261227T141500Z", "waves": ["shop_w1", "cafe_w1"]})
        self.assertIn(NoticeDismissed(notice="20261227T141500Z"), list_recorded_events(self.paths.state_root))

    def test_should_leave_shown_the_notice_of_another_tick(self):
        # Arrange
        append_event(self.paths, PARKED_AGAIN, WaveParked(wave="shop_w1", reason="forge_account"))
        append_event(self.paths, RESUMED_AGAIN, WaveResumed(wave="shop_w1", reason="forge_account", by_tick=True))

        # Act
        document = COMMAND.run(Namespace(notice="20261228T091000Z"), create_test_runtime(self.paths))

        # Assert
        self.assertEqual(document, {"schema_version": 1, "notice": "20261228T091000Z", "waves": ["shop_w1"]})

    def test_should_refuse_a_notice_that_is_not_shown(self):
        # Arrange
        append_event(self.paths, RESUMED, NoticeDismissed(notice="20261227T141500Z"))
        rows = [("dismissed already", "20261227T141500Z"), ("never made", "20200101T000000Z")]
        for case, notice in rows:
            with self.subTest(case):
                # Act
                with self.assertRaises(BrigadeError) as refused:
                    COMMAND.run(Namespace(notice=notice), create_test_runtime(self.paths))

                # Assert
                self.assertEqual(
                    str(refused.exception), f"no notice {notice} is shown: brigade status names those that are"
                )

    def test_should_say_which_notice_is_shown_no_more(self):
        # Act
        text = COMMAND.render_text({"schema_version": 1, "notice": "20261227T141500Z", "waves": ["shop_w1", "cafe_w1"]})

        # Assert
        self.assertEqual(text, "dismissed the notice 20261227T141500Z of the resume of shop_w1, cafe_w1")
