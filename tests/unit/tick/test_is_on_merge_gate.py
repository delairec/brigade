import unittest
from datetime import UTC, datetime

from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts
from brigade.tick.build_snapshot import ProjectFacts, RecordedVerdict, TaskFacts, WaveFacts
from brigade.tick.is_on_merge_gate import is_on_merge_gate

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
HEAD = "0123abc"
SHOP = ProjectFacts(name="shop", slots=4)
PASSED = PullRequestFacts(
    number=7,
    state="open",
    checks=(CheckConclusion(name="tests", conclusion="success"),),
    review=None,
    behind=False,
    head=HEAD,
    base="main",
    updated_at=NOW,
)


class IsOnMergeGateTest(unittest.TestCase):
    def test_should_open_on_a_verdict_passed_at_the_head_of_the_pull_request_alone(self):
        # Arrange
        rows = [
            ("passed at the head", RecordedVerdict(head=HEAD, verdict="pass"), True),
            ("changes asked at the head", RecordedVerdict(head=HEAD, verdict="changes"), False),
            ("passed at an earlier head", RecordedVerdict(head="7654321", verdict="pass"), False),
        ]
        for name, verdict, expected in rows:
            with self.subTest(name):
                task = TaskFacts(name="S3", branch="feature/S3-task", pull_request=PASSED, verdict=verdict)
                wave = WaveFacts(project="shop", wave="shop_w1", tasks=(task,), states={"S3": "verified"})

                # Act
                is_on_gate = is_on_merge_gate(wave, task, SHOP, NOW)

                # Assert
                self.assertEqual(is_on_gate, expected)
