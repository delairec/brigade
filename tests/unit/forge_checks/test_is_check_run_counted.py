import unittest

from brigade.forge_checks.check_rules import CheckRules
from brigade.forge_checks.is_check_run_counted import is_check_run_counted

EVERY_RUN = CheckRules(required=(), counts_every_run=True)
NO_RUN = CheckRules(required=(), counts_every_run=False)
UNIT_ALONE = CheckRules(required=("unit",), counts_every_run=False)


class IsCheckRunCountedTest(unittest.TestCase):
    def test_should_count_a_required_run_or_where_none_is_required_every_run_neither_neutral_nor_skipped(self):
        for case, rules, name, conclusion, expected in [
            ("required", UNIT_ALONE, "unit", "neutral", True),
            ("optional", UNIT_ALONE, "preview", "failure", False),
            ("every run counts", EVERY_RUN, "preview", "failure", True),
            ("every run counts, neutral", EVERY_RUN, "preview", "neutral", False),
            ("every run counts, skipped", EVERY_RUN, "preview", "skipped", False),
            ("no run counts", NO_RUN, "preview", "failure", False),
        ]:
            with self.subTest(case=case):
                # Act
                is_counted = is_check_run_counted(rules, name, conclusion)

                # Assert
                self.assertEqual(is_counted, expected)
