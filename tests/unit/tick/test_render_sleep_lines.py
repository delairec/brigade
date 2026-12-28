import unittest

from brigade.tick.render_sleep_lines import render_sleep_lines

MERGE = {"act": "the merge of pull request 7 of shop", "project": "shop", "pull_request": 7}
OAK_NOT_WATCHED = {"project": "oak", "error": "no route to host", "since": "2026-12-28T10:30:00Z"}


def create_asleep(reason: str, count: int, awaits: list[dict]) -> dict:
    return {
        "since": "2026-12-28T10:00:00Z",
        "count": count,
        "reason": reason,
        "awaits": awaits,
        "wake": "brigade scheduler wake",
    }


class RenderSleepLinesTest(unittest.TestCase):
    def test_should_print_the_sleep_what_it_awaits_the_waking_command_and_the_projects_not_watched(self):
        # Arrange
        nothing_awaited = []
        every_project_watched = []
        for name, asleep, watch_failures, expected in [
            ("awake", None, every_project_watched, []),
            (
                "nothing left",
                create_asleep("nothing_left", 3, nothing_awaited),
                every_project_watched,
                [
                    "asleep     since 2026-12-28T10:00:00Z, after 3 ticks with nothing left",
                    "wake       brigade scheduler wake",
                ],
            ),
            (
                "awaiting the user alone, a project not watched",
                create_asleep("user_alone", 12, [MERGE]),
                [OAK_NOT_WATCHED],
                [
                    "asleep     since 2026-12-28T10:00:00Z, after 12 ticks awaiting you alone",
                    "awaits     the merge of pull request 7 of shop",
                    "wake       brigade scheduler wake",
                    "unwatched  oak since 2026-12-28T10:30:00Z: no route to host",
                ],
            ),
        ]:
            with self.subTest(name):
                # Act
                lines = render_sleep_lines({"asleep": asleep, "watch_failures": watch_failures})

                # Assert
                self.assertEqual(lines, expected)
