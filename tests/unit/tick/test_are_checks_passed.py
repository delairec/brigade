import unittest
from datetime import UTC, datetime

from brigade.system.pull_request_facts import CheckConclusion, PullRequestFacts
from brigade.tick.are_checks_passed import are_checks_passed
from brigade.tick.build_snapshot import ProjectFacts

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
SHOP = ProjectFacts(name="shop", slots=4)


class AreChecksPassedTest(unittest.TestCase):
    def test_should_pass_the_checks_concluded_success_neutral_or_skipped_alone(self):
        for conclusion, expected in [
            ("success", True),
            ("neutral", True),
            ("skipped", True),
            ("failure", False),
            ("cancelled", False),
            ("pending", False),
            ("awaited", False),
            ("not_started", False),
        ]:
            with self.subTest(conclusion=conclusion):
                # Arrange
                pull_request = PullRequestFacts(
                    number=42,
                    state="open",
                    checks=(
                        CheckConclusion(name="tests", conclusion="success"),
                        CheckConclusion(name="lint", conclusion=conclusion),
                    ),
                    review=None,
                    behind=False,
                    head="0123abc",
                    base="main",
                    updated_at=datetime(2026, 10, 6, 11, 0, tzinfo=UTC),
                )

                # Act
                is_passed = are_checks_passed(pull_request, SHOP, NOW)

                # Assert
                self.assertEqual(is_passed, expected)
