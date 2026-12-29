"""Independent chart, rule-profile and index-routing regressions."""

import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from analyze_stats import _rule_profile_rows
from audit_chart import SVG_PATH, compare_svg
from bankroll_sim import SimConfig
from cards import Card
from composition_ev import exact_evs
from deviations import deviation_action, index_spot
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action


def cards(*ranks):
    return Hand([Card(rank, "♠") for rank in ranks])


class ChartAlignmentTests(unittest.TestCase):
    def test_reference_svg_matches_default_strategy(self):
        self.assertEqual(compare_svg(), (350, []))

    def test_svg_audit_detects_changed_cell(self):
        tree = ET.parse(SVG_PATH)
        for node in tree.getroot().iter("{http://www.w3.org/2000/svg}text"):
            if node.get("x") == "393.7" and node.get("y") == "1381.0":
                node.text = "Ds"
                break
        else:
            self.fail("reference cell not found")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chart.svg"
            tree.write(path, encoding="utf-8")
            self.assertEqual(compare_svg(path)[1], [("soft", "A,7", "2", "Ds", "S")])

    def test_soft_18_vs_2_depends_on_17_rule_and_double_availability(self):
        up = Card("2", "♣")
        for s17, expected in ((True, Action.STAND), (False, Action.DOUBLE)):
            engine = Engine(RuleConfig(s17=s17), seed=1)
            hand = cards("A", "7")
            legal = engine.get_legal_actions(hand, 0)
            self.assertEqual(engine.get_correct_action(hand, up, legal), expected)
            hand = cards("A", "2", "5")
            legal = engine.get_legal_actions(hand, 0)
            self.assertEqual(engine.get_correct_action(hand, up, legal), Action.STAND)

    def test_pair_treated_as_total_uses_index(self):
        engine = Engine(RuleConfig(), seed=1)
        for hand, up, tc, expected in (
            (cards("5", "5"), Card("10", "♣"), 4, Action.DOUBLE),
            (cards("6", "6"), Card("2", "♣"), 3, Action.STAND),
        ):
            legal = engine.get_legal_actions(hand, 3)
            basic = engine.get_correct_action(hand, up, legal)
            spot = index_spot(hand, up, legal)
            self.assertEqual(deviation_action(spot, tc, basic, legal), expected)

    def test_fives_can_be_split_but_are_played_as_hard_ten(self):
        engine = Engine(RuleConfig(), seed=1)
        hand = cards("5", "5")
        up = Card("10", "♣")
        legal = engine.get_legal_actions(hand, 0)
        self.assertIn(Action.SPLIT, legal)
        basic = engine.get_correct_action(hand, up, legal)
        self.assertEqual(basic, Action.HIT)
        self.assertEqual(index_spot(hand, up, legal), "10 v T")
        self.assertEqual(deviation_action("10 v T", 4, basic, legal), Action.DOUBLE)

    def test_mixed_tens_split_index_and_rank_restriction(self):
        hand = cards("10", "J")
        up = Card("5", "♣")
        for by_value in (True, False):
            engine = Engine(RuleConfig(split_tens_by_value=by_value), seed=1)
            legal = engine.get_legal_actions(hand, 0)
            self.assertEqual(Action.SPLIT in legal, by_value)
            basic = engine.get_correct_action(hand, up, legal)
            spot = index_spot(hand, up, legal)
            self.assertEqual(deviation_action(spot, 5, basic, legal),
                             Action.SPLIT if by_value else Action.STAND)

    def test_optional_composition_exceptions(self):
        for s17 in (True, False):
            standard = Engine(RuleConfig(s17=s17), seed=1)
            advanced = Engine(RuleConfig(s17=s17, composition_dependent=True), seed=1)
            for hand, up, normal, special in (
                (cards("8", "7"), Card("K", "♣"), Action.SURRENDER_OR_HIT, Action.HIT),
                (cards("10", "2"), Card("4", "♣"), Action.STAND,
                 Action.HIT if s17 else Action.STAND),
                (cards("9", "6"), Card("K", "♣"), Action.SURRENDER_OR_HIT,
                 Action.SURRENDER_OR_HIT),
            ):
                for engine, expected in ((standard, normal), (advanced, special)):
                    self.assertEqual(engine.get_correct_action(
                        hand, up, engine.get_legal_actions(hand, 0)), expected)
            split_hand = cards("8", "7")
            split_hand.is_split = True
            self.assertEqual(advanced.get_correct_action(
                split_hand, Card("K", "♣"), advanced.get_legal_actions(split_hand, 1)), Action.HIT)
            split_hand = cards("10", "2")
            split_hand.is_split = True
            self.assertEqual(advanced.get_correct_action(
                split_hand, Card("4", "♣"), advanced.get_legal_actions(split_hand, 1)), Action.STAND)
        with self.assertRaises(ValueError):
            Engine(RuleConfig(num_decks=4, composition_dependent=True), seed=1)
        with self.assertRaises(ValueError):
            SimConfig(rules=RuleConfig(composition_dependent=True)).validate()

    def test_exact_s17_ten_two_exception(self):
        ev = exact_evs(["10", "2"], "4")
        self.assertAlmostEqual(ev["H"], -0.210364258, places=8)
        self.assertAlmostEqual(ev["S"], -0.211115306, places=8)
        self.assertGreater(ev["H"], ev["S"])

    def test_report_keeps_legacy_and_rule_profiles_separate(self):
        rows = _rule_profile_rows([
            {"was_correct": True},
            {"was_correct": False, "rules": {"num_decks": 6, "s17": True,
             "das": True, "surrender": True, "resplit_aces": True, "penetration": .75}},
        ])
        self.assertTrue(any("Legacy / unspecified" in row for row in rows))
        self.assertTrue(any("6D S17" in row and "0/1" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
