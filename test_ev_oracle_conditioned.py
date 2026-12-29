"""Targeted tests for the burn-pile EV oracle conditioning."""

import random
import unittest

from ev_oracle import (
    _burn_parameters, _sample_burn_pile, _conditioned_trial,
    compare_conditioned_actions, ev_for_cell, estimate_conditioned_insurance,
)
from hi_lo import HI_LO_VALUES
from strategy import Action


class TestConditionedOracle(unittest.TestCase):
    def test_impossible_requests_fail_before_sampling(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            ev_for_cell("10,6", "T", Action.SPLIT, 10, random.Random(1))
        with self.assertRaisesRegex(ValueError, "unavailable"):
            compare_conditioned_actions("10,6", "T", [Action.SPLIT], 2, 10, random.Random(1))
        with self.assertRaises(ValueError):
            estimate_conditioned_insurance("A,5", 2, 0, random.Random(1))
        with self.assertRaises(ValueError):
            ev_for_cell("10,6", "T", Action.HIT, 1, random.Random(1))

    def test_burn_pile_has_exact_rc_and_respects_per_rank_feasibility(self):
        burn = _sample_burn_pile(24, 12, random.Random(9))
        self.assertIsNotNone(burn)
        self.assertEqual(len(burn), 24)
        self.assertEqual(sum(HI_LO_VALUES[card.rank] for card in burn), 12)
        from collections import Counter
        self.assertTrue(all(count <= 24 for count in Counter(c.rank for c in burn).values()))

    def test_actual_decision_tc_uses_burn_and_visible_cards_but_not_hole(self):
        ranks = ["10", "6"]
        burn_size, burn_rc = _burn_parameters(ranks, "10", 3.2)
        trial = _conditioned_trial(ranks, "10", 3.2, burn_size, burn_rc,
                                   random.Random(7))
        self.assertIsNotNone(trial)
        _engine, _player, _dealer, actual_tc, tc_int = trial
        self.assertAlmostEqual(actual_tc, 3.2, delta=0.5)
        self.assertEqual(tc_int, 3)

    def test_paired_comparison_reports_actual_tc_and_paired_margin(self):
        result = compare_conditioned_actions("10,6", "T",
                                             [Action.STAND, Action.HIT],
                                             3.2, 20, random.Random(17))
        self.assertEqual(result.trials, 20)
        self.assertEqual((result.actual_tc_int_min, result.actual_tc_int_max), (3, 3))
        self.assertIn(("S", "H"), result.paired_differences)
        self.assertEqual(result.estimates["S"].trials, 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
