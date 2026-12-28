import unittest

from brigade.tick.sleep_record import Awaited, DueInstant, Sleep, SleepRecord, WatchFailure

RECORD = SleepRecord(
    sleep=Sleep(
        since="2026-12-28T10:00:00Z",
        count=12,
        reason="user_alone",
        awaits=(Awaited(act="the merge of pull request 7 of oak", project="oak", pull_request=7),),
    ),
    ticks_with_nothing_left=0,
    ticks_at_rest=12,
    sleeps_at_next_rest=False,
    woken_at=None,
    last_watch="2026-12-28T10:05:00Z",
    last_full_tick="2026-12-28T10:00:00Z",
    commands_run=2,
    configuration_digest="c0ffee",
    refs={"oak": {"main": "1111111", "integration/tides": None}},
    due_instants=(DueInstant(what="the wave oak_w1 resumes", at="2026-12-28T12:00:00Z"),),
    holds=("main is red",),
    watch_failures={"elm": WatchFailure(error="git ls-remote exited 128", since="2026-12-28T10:05:00Z")},
)
DOCUMENT = {
    "schema_version": 1,
    "sleep": {
        "since": "2026-12-28T10:00:00Z",
        "count": 12,
        "reason": "user_alone",
        "awaits": [{"act": "the merge of pull request 7 of oak", "project": "oak", "pull_request": 7}],
    },
    "ticks_with_nothing_left": 0,
    "ticks_at_rest": 12,
    "sleeps_at_next_rest": False,
    "woken_at": None,
    "last_watch": "2026-12-28T10:05:00Z",
    "last_full_tick": "2026-12-28T10:00:00Z",
    "commands_run": 2,
    "configuration_digest": "c0ffee",
    "refs": {"oak": {"main": "1111111", "integration/tides": None}},
    "due_instants": [{"what": "the wave oak_w1 resumes", "at": "2026-12-28T12:00:00Z"}],
    "holds": ["main is red"],
    "watch_failures": {"elm": {"error": "git ls-remote exited 128", "since": "2026-12-28T10:05:00Z"}},
}


class SleepRecordTest(unittest.TestCase):
    def test_should_read_what_the_ticks_and_the_watch_kept(self):
        # Act
        record = SleepRecord.from_document(DOCUMENT)

        # Assert
        self.assertEqual(record, RECORD)

    def test_should_read_a_tick_awake(self):
        # Arrange
        awake = {**DOCUMENT, "sleep": None}

        # Act
        record = SleepRecord.from_document(awake)

        # Assert
        self.assertEqual(record.sleep, None)
