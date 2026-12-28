import unittest

from brigade.ledger.run_profiled import FamilyProfile, FirstContext, RunProfiled
from brigade.profiles.fold_cost_by_part import fold_cost_by_part

NO_CHECKS = ()
NO_FAMILIES = {}


def create_family(cost_usd: float | None) -> FamilyProfile:
    return FamilyProfile(acts=1.0, result_size=0, cost_usd=cost_usd)


def create_profile(families: dict[str, float | None], first_context: FirstContext | None = None) -> RunProfiled:
    profiles = dict(zip(families, map(create_family, families.values()), strict=True))
    return RunProfiled(
        run="r1", segment=1, reading="whole", families=profiles, checks=NO_CHECKS, first_context=first_context
    )


class FoldCostByPartTest(unittest.TestCase):
    def test_should_fold_each_family_into_the_part_the_page_history_shows(self):
        for families, part in [
            (
                (
                    "search",
                    "code_read",
                    "diff",
                    "project_corpus",
                    "instructions_corpus",
                    "repository_state",
                    "forge_state",
                    "brigade_state",
                ),
                "finding_and_reading_code",
            ),
            (
                (
                    "package",
                    "progress",
                    "format",
                    "delivery",
                    "answer",
                    "wait",
                    "scratch",
                    "oversized_output",
                    "help",
                ),
                "steps_a_program_could_do",
            ),
            (("edit", "text", "script"), "deciding_and_writing"),
            (("test", "lint", "gate", "mutation"), "tests_and_checks"),
            (("other",), "other"),
        ]:
            for family in families:
                with self.subTest(family=family):
                    # Act
                    costs = fold_cost_by_part(create_profile({family: 0.5}))

                    # Assert
                    self.assertEqual(costs, {part: 0.5})

    def test_should_add_up_the_families_of_a_part_and_the_first_context_among_the_steps_a_program_could_do(self):
        # Arrange
        profile = create_profile({"search": 0.5, "diff": 0.25, "wait": 1.0}, FirstContext(tokens=10, cost_usd=2.0))

        # Act
        costs = fold_cost_by_part(profile)

        # Assert
        self.assertEqual(costs, {"finding_and_reading_code": 0.75, "steps_a_program_could_do": 3.0})

    def test_should_hold_no_cost_of_a_client_that_reports_none(self):
        for profile in (
            create_profile({"search": None}, FirstContext(tokens=10)),
            create_profile(NO_FAMILIES),
        ):
            with self.subTest(profile=profile):
                # Act
                costs = fold_cost_by_part(profile)

                # Assert
                self.assertEqual(costs, {})
