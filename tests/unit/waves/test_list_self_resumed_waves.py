import unittest
from datetime import UTC, datetime

from brigade.ledger.ledger_entry import LedgerEntry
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
SOON_AFTER = datetime(2026, 12, 27, 14, 20, tzinfo=UTC)


class ListSelfResumedWavesTest(unittest.TestCase):
    def test_should_list_a_wave_the_tick_resumed_from_the_forge_account_with_how_long_it_was_parked(self):
        # Act
        resumed = list_self_resumed_waves((STARTED, PARKED, RESUMED_BY_THE_TICK), SOON_AFTER)

        # Assert
        self.assertEqual(
            resumed,
            [{"wave": "shop_w1", "project": "shop", "resumed_at": "2026-12-27T14:15:00Z", "parked_s": 8100}],
        )

    def test_should_count_no_time_parked_when_the_clock_went_back_since_the_park(self):
        # Act
        resumed = list_self_resumed_waves((STARTED, PARKED_IN_THE_FUTURE, RESUMED_BY_THE_TICK), SOON_AFTER)

        # Assert
        self.assertEqual(
            resumed, [{"wave": "shop_w1", "project": "shop", "resumed_at": "2026-12-27T14:15:00Z", "parked_s": 0}]
        )

    def test_should_list_it_for_24_hours_alone(self):
        # Arrange
        rows = [
            ("a second before", datetime(2026, 12, 28, 14, 14, 59, tzinfo=UTC), 1),
            ("24 hours after", datetime(2026, 12, 28, 14, 15, tzinfo=UTC), 0),
        ]
        for name, now, expected in rows:
            with self.subTest(name):
                # Act
                resumed = list_self_resumed_waves((STARTED, PARKED, RESUMED_BY_THE_TICK), now)

                # Assert
                self.assertEqual(len(resumed), expected)

    def test_should_leave_out_a_wave_resumed_by_hand_or_from_the_quota(self):
        # Arrange
        rows = [("by hand", RESUMED_BY_HAND), ("from the quota", RESUMED_FROM_THE_QUOTA)]
        for name, resume in rows:
            with self.subTest(name):
                # Act
                resumed = list_self_resumed_waves((STARTED, PARKED, resume), SOON_AFTER)

                # Assert
                self.assertEqual(resumed, [])
