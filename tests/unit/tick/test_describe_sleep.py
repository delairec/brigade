import unittest

from brigade.tick.describe_sleep import describe_sleep
from brigade.tick.sleep_record import Awaited, Sleep, SleepRecord, WatchFailure


class DescribeSleepTest(unittest.TestCase):
    def test_should_say_since_when_what_it_awaits_the_waking_command_and_the_projects_not_watched(self):
        # Arrange
        merge = Awaited(act="the merge of pull request 7 of shop", project="shop", pull_request=7)
        record = SleepRecord(
            sleep=Sleep(since="2026-12-28T10:00:00Z", count=12, reason="user_alone", awaits=(merge,)),
            last_watch="2026-12-28T11:00:00Z",
            watch_failures={"oak": WatchFailure(error="no route to host", since="2026-12-28T10:30:00Z")},
        )

        # Act
        document = describe_sleep(record)

        # Assert
        self.assertEqual(
            document,
            {
                "asleep": {
                    "since": "2026-12-28T10:00:00Z",
                    "count": 12,
                    "reason": "user_alone",
                    "awaits": [{"act": "the merge of pull request 7 of shop", "project": "shop", "pull_request": 7}],
                    "wake": "brigade scheduler wake",
                },
                "woken_at": None,
                "last_watch": "2026-12-28T11:00:00Z",
                "watch_failures": [{"project": "oak", "error": "no route to host", "since": "2026-12-28T10:30:00Z"}],
            },
        )

    def test_should_say_an_awake_tick_was_woken_and_has_run_no_full_tick_since(self):
        # Act
        document = describe_sleep(SleepRecord(woken_at="2026-12-28T11:02:00Z"))

        # Assert
        self.assertEqual(
            document,
            {"asleep": None, "woken_at": "2026-12-28T11:02:00Z", "last_watch": None, "watch_failures": []},
        )
