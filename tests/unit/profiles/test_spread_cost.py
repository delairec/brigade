import unittest

from brigade.profiles.spread_cost import CostSpread, spread_cost
from tests.unit.profiles.create_recorded_acts import create_act, create_record, create_turn, create_usage


class SpreadCostTest(unittest.TestCase):
    def test_should_charge_a_turn_to_the_acts_it_issues_and_what_it_adds_to_the_cache_to_the_acts_that_brought_it(self):
        # Arrange
        record = create_record(
            turns=(
                create_turn(usage=create_usage(output_tokens=20, cache_creation=100)),
                create_turn(usage=create_usage(output_tokens=0, cache_creation=50, cache_read=1000)),
            ),
            acts=(
                create_act("read", result_size=300),
                create_act("search", result_size=100),
                create_act("text", turn=1),
            ),
        )

        # Act
        spread = spread_cost(record, cost_usd=5.0)

        # Assert
        self.assertEqual(spread, CostSpread(first_context=2.0, by_act=(1.25, 0.75, 1.0)))

    def test_should_charge_what_brought_nothing_in_equal_shares(self):
        # Arrange
        record = create_record(
            turns=(create_turn(), create_turn(usage=create_usage(output_tokens=0, cache_creation=50))),
            acts=(create_act("edit"), create_act("edit"), create_act("text", turn=1)),
        )

        # Act
        spread = spread_cost(record, cost_usd=1.0)

        # Assert
        self.assertEqual(spread, CostSpread(first_context=0.0, by_act=(0.5, 0.5, 0.0)))

    def test_should_charge_a_turn_that_issues_no_act_to_the_next_act_and_the_last_one_to_the_act_before(self):
        # Arrange
        record = create_record(
            turns=(
                create_turn(usage=create_usage(output_tokens=10)),
                create_turn(usage=create_usage(output_tokens=0, cache_creation=25)),
                create_turn(usage=create_usage(output_tokens=10)),
                create_turn(usage=create_usage(output_tokens=20)),
                create_turn(usage=create_usage(output_tokens=10)),
            ),
            acts=(create_act("read", turn=2), create_act("search", turn=3)),
        )

        # Act
        spread = spread_cost(record, cost_usd=6.0)

        # Assert
        self.assertEqual(spread, CostSpread(first_context=0.0, by_act=(3.0, 3.0)))

    def test_should_leave_the_whole_cost_to_the_first_context_of_a_segment_without_an_act(self):
        for tokens_created in (100, 0, None):
            with self.subTest(tokens_created=tokens_created):
                # Arrange
                usage = create_usage(output_tokens=10, cache_creation=tokens_created)

                # Act
                spread = spread_cost(create_record(turns=(create_turn(usage=usage),), acts=()), cost_usd=0.4)

                # Assert
                self.assertEqual(spread, CostSpread(first_context=0.4, by_act=()))

    def test_should_spread_no_cost_the_client_does_not_report_or_gives_no_token_for(self):
        # Arrange
        turns = (create_turn(usage=create_usage(output_tokens=10, cache_creation=None)),)
        for cost_usd, record in [
            (None, create_record(turns=turns, acts=())),
            (1.0, create_record(turns=turns, acts=(), token_weights=None)),
            (1.0, create_record(turns=(create_turn(),), acts=())),
        ]:
            with self.subTest(cost_usd=cost_usd, record=record):
                # Act
                spread = spread_cost(record, cost_usd=cost_usd)

                # Assert
                self.assertIsNone(spread)
