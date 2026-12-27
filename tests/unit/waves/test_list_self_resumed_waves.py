import unittest
from datetime import UTC, datetime

from brigade.ledger.ledger_entry import LedgerEntry
from brigade.ledger.notice_dismissed import NoticeDismissed
from brigade.ledger.wave_parked import WaveParked
from brigade.ledger.wave_resumed import WaveResumed
from brigade.ledger.wave_started import WaveStarted
from brigade.waves.list_self_resumed_waves import list_self_resumed_waves

STARTED = LedgerEntry(
    instant=datetime(2026, 12, 27, 11, 0, tzinfo=UTC),
    event=WaveStarted(wave="shop_w1", project="shop", branch="main", tasks=("S1",)),
)
PARKED = LedgerEntry(
    instant=datetime(2026, 12, 27, 12, 0, tzinfo=UTC), event=WaveParked(wave="shop_w1", reason="forge_account")
)
RESUMED_BY_THE_TICK = LedgerEntry(
    instant=datetime(2026, 12, 27, 14, 15, tzinfo=UTC),
    event=WaveResumed(wave="shop_w1", reason="forge_account", by_tick=True),
)
RESUMED_BY_HAND = LedgerEntry(
    instant=datetime(2026, 12, 27, 14, 15, tzinfo=UTC), event=WaveResumed(wave="shop_w1", reason="forge_account")
)
RESUMED_FROM_THE_QUOTA = LedgerEntry(
    instant=datetime(2026, 12, 27, 14, 15, tzinfo=UTC), event=WaveResumed(wave="shop_w1", reason="quota", by_tick=True)
)
PARKED_IN_THE_FUTURE = LedgerEntry(
    instant=datetime(2026, 12, 27, 15, 0, tzinfo=UTC), event=WaveParked(wave="shop_w1", reason="forge_account")
)
PARKED_IN_THE_NEXT_MONTH = LedgerEntry(
    instant=datetime(2027, 1, 1, 1, 0, tzinfo=UTC), event=WaveParked(wave="shop_w1", reason="forge_account")
)
RESUMED_BY_HAND_AT_THIRTEEN = LedgerEntry(
    instant=datetime(2026, 12, 27, 13, 0, tzinfo=UTC), event=WaveResumed(wave="shop_w1", reason="forge_account")
)
PARKED_AGAIN = LedgerEntry(
    instant=datetime(2026, 12, 28, 9, 0, tzinfo=UTC), event=WaveParked(wave="shop_w1", reason="forge_account")
)
RESUMED_AGAIN = LedgerEntry(
    instant=datetime(2026, 12, 28, 9, 10, tzinfo=UTC),
    event=WaveResumed(wave="shop_w1", reason="forge_account", by_tick=True),
)
DISMISSED = LedgerEntry(
    instant=datetime(2026, 12, 27, 18, 0, tzinfo=UTC), event=NoticeDismissed(notice="20261227T141500Z")
)


class ListSelfResumedWavesTest(unittest.TestCase):
    def test_should_list_a_wave_the_tick_resumed_from_the_forge_account_with_how_long_it_was_parked(self):
        # Act
        resumed = list_self_resumed_waves((STARTED, PARKED, RESUMED_BY_THE_TICK))

        # Assert
        self.assertEqual(
            resumed,
            [
                {
                    "notice": "20261227T141500Z",
                    "wave": "shop_w1",
                    "project": "shop",
                    "resumed_at": "2026-12-27T14:15:00Z",
                    "parked_s": 8100,
                }
            ],
        )

    def test_should_count_no_time_parked_when_the_clock_went_back_since_the_park(self):
        # Act
        resumed = list_self_resumed_waves((STARTED, PARKED_IN_THE_FUTURE, RESUMED_BY_THE_TICK))

        # Assert
        self.assertEqual(resumed[0]["parked_s"], 0)

    def test_should_count_no_time_parked_when_the_park_dated_in_the_next_month_is_read_after_its_resume(self):
        # Arrange
        rows = [
            ("the first park of the wave", (STARTED, RESUMED_BY_THE_TICK, PARKED_IN_THE_NEXT_MONTH)),
            (
                "a park after one resumed by hand",
                (STARTED, PARKED, RESUMED_BY_HAND_AT_THIRTEEN, RESUMED_BY_THE_TICK, PARKED_IN_THE_NEXT_MONTH),
            ),
        ]
        for name, entries in rows:
            with self.subTest(name):
                # Act
                resumed = list_self_resumed_waves(entries)

                # Assert
                self.assertEqual(resumed[0]["parked_s"], 0)

    def test_should_leave_out_a_resume_whose_notice_is_dismissed(self):
        # Act
        resumed = list_self_resumed_waves((STARTED, PARKED, RESUMED_BY_THE_TICK, DISMISSED))

        # Assert
        self.assertEqual(resumed, [])

    def test_should_list_a_later_resume_of_the_wave_under_a_notice_of_its_own(self):
        # Act
        resumed = list_self_resumed_waves(
            (STARTED, PARKED, RESUMED_BY_THE_TICK, DISMISSED, PARKED_AGAIN, RESUMED_AGAIN)
        )

        # Assert
        self.assertEqual(
            resumed,
            [
                {
                    "notice": "20261228T091000Z",
                    "wave": "shop_w1",
                    "project": "shop",
                    "resumed_at": "2026-12-28T09:10:00Z",
                    "parked_s": 600,
                }
            ],
        )

    def test_should_leave_out_a_wave_resumed_by_hand_or_from_the_quota(self):
        # Arrange
        rows = [("by hand", RESUMED_BY_HAND), ("from the quota", RESUMED_FROM_THE_QUOTA)]
        for name, resume in rows:
            with self.subTest(name):
                # Act
                resumed = list_self_resumed_waves((STARTED, PARKED, resume))

                # Assert
                self.assertEqual(resumed, [])
