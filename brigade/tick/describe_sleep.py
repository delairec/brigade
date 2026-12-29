from dataclasses import asdict

from brigade.tick.sleep_record import SleepRecord

WAKING_COMMAND = "brigade scheduler wake"
AWAKE = None


def describe_sleep(record: SleepRecord) -> dict:
    sleep = record.sleep
    return {
        "asleep": (
            AWAKE
            if sleep is None
            else {**asdict(sleep), "awaits": [asdict(awaited) for awaited in sleep.awaits], "wake": WAKING_COMMAND}
        ),
        "woken_at": record.woken_at,
        "last_watch": record.last_watch,
        "watch_failures": [
            {"project": project, "error": failure.error, "since": failure.since}
            for project, failure in record.watch_failures.items()
        ],
    }
