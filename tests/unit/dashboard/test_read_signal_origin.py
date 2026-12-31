import unittest

from brigade.dashboard.read_signal_origin import SignalOrigin, read_signal_origin


def create_signal(kind: str, fingerprint: str, project: str | None) -> dict:
    return {"kind": kind, "fingerprint": fingerprint, "project": project}


class ReadSignalOriginTest(unittest.TestCase):
    def test_should_group_a_signal_under_what_recorded_it_and_name_its_subject(self):
        # Arrange
        rows = [
            (
                "a scan",
                create_signal("scan", "stale_branches_oak:oak:fix/tests-ledger-across-months", "oak"),
                SignalOrigin(group="Scan stale_branches_oak", subject="fix/tests-ledger-across-months", wave=None),
            ),
            (
                "a stall",
                {**create_signal("stall", "stall:oak:oak_w57:B91", "oak"), "last_action": "2026-11-18T01:00:01Z"},
                SignalOrigin(group="Stalls", subject="B91", wave="oak_w57", last_action="2026-11-18T01:00:01Z"),
            ),
            (
                "a check run of a pull request",
                create_signal("check_run", "cr:oak:455:Dead code by vulture:448d16d9", "oak"),
                SignalOrigin(group="Check runs", subject="PR 455 · Dead code by vulture", wave=None),
            ),
            (
                "a check run of a branch",
                create_signal("check_run", "cr:oak:main:Lint: ruff:77dff3a5", "oak"),
                SignalOrigin(group="Check runs", subject="main · Lint: ruff", wave=None),
            ),
            (
                "an optional check",
                create_signal("optional_check", "optional_check:oak:Preview: pages", "oak"),
                SignalOrigin(group="Optional checks", subject="Preview: pages", wave=None),
            ),
            (
                "a required check that never started",
                create_signal("missing_check", "missing_check:oak:Lint", "oak"),
                SignalOrigin(group="Checks never started", subject="Lint", wave=None),
            ),
            (
                "a note",
                create_signal("note", "note:474fa40ae4db", "oak"),
                SignalOrigin(group="Notes", subject="oak", wave=None),
            ),
            (
                "a registered tool replaced by the tick",
                {
                    **create_signal("tool_replaced", "tool_replaced:node:2026-10-19T09:00:00Z", None),
                    "registered_tool": {
                        "name": "node",
                        "path": "/opt/v1/node",
                        "replaced_by": "/opt/v2/node",
                        "command": None,
                        "candidates": [],
                    },
                },
                SignalOrigin(
                    group="Registered tools",
                    subject="node is gone from /opt/v1/node: the tick registered /opt/v2/node",
                    wave=None,
                ),
            ),
            (
                "a review thread of no project",
                create_signal("review_thread", "rt:PRRT_kwDO", None),
                SignalOrigin(group="Review threads", subject="-", wave=None),
            ),
            (
                "an action on hold",
                {
                    **create_signal("action_on_hold", "action_on_hold:LaunchTask:task=B91:2026-11-18T01:00:01Z", "oak"),
                    "on_hold": {"action": "LaunchTask", "project": "oak", "wave": "oak_w57", "task": "B91"},
                },
                SignalOrigin(
                    group="Actions on hold", subject="launch task on project oak, wave oak_w57, task B91", wave=None
                ),
            ),
            (
                "a parked order",
                create_signal("order_parked", "order_parked:prune:20261118T101500Z-a1b2c3", "oak"),
                SignalOrigin(group="order_parked", subject="oak", wave=None),
            ),
        ]
        for case, signal, expected in rows:
            with self.subTest(case=case):
                # Act
                origin = read_signal_origin(signal)

                # Assert
                self.assertEqual(origin, expected)
