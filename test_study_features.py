"""Regression checks for rule profiles, counting, EV and bankroll study."""

import math
import random
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bankroll_sim import SimConfig, _round, bet_units, parse_ramp, run_experiment, run_path
from composition_ev import exact_evs
from drill_stats import DrillStatsStore
from cards import Card
from engine import Engine
from hand import Hand
from hi_lo import HiLoCounter
from hand import HandType
from index_study import study
from mastery import count_band, is_mastered, mastery_report, review_bonus
from rules import RuleConfig
from strategy import Action, lookup_for_rules
from true_count_drill import CountQuestion, grade_question, make_question, render_tray, run_true_count_drill


class StudyTests(unittest.TestCase):
    def test_exact_ev_matches_published_six_deck_values(self):
        # Wizard of Odds Appendix 9, 6D S17, after peek.
        for cards, hit, stand in [(["8", "7"], -.499763, -.536220),
                                  (["9", "6"], -.505345, -.540408),
                                  (["10", "5"], -.503907, -.540055)]:
            ev = exact_evs(cards, "T")
            self.assertAlmostEqual(ev["H"], hit, places=6)
            self.assertAlmostEqual(ev["S"], stand, places=6)
            self.assertEqual(ev["R"], -.5)
        with self.assertRaises(ValueError):
            exact_evs(["8", "8"], "T")

    def test_rule_profiles_and_fallbacks(self):
        default = RuleConfig()
        no_das = RuleConfig(das=False, surrender=False)
        self.assertEqual(lookup_for_rules(HandType.PAIR, 4, "6", default), Action.SPLIT)
        self.assertEqual(lookup_for_rules(HandType.PAIR, 4, "6", no_das), Action.HIT)
        self.assertEqual(lookup_for_rules(HandType.PAIR, 6, "2", no_das), Action.HIT)
        self.assertEqual(lookup_for_rules(HandType.PAIR, 6, "3", no_das), Action.SPLIT)
        self.assertEqual(lookup_for_rules(HandType.HARD, 16, "T", no_das), Action.HIT)
        with self.assertRaises(ValueError):
            lookup_for_rules(HandType.HARD, 16, "T", RuleConfig(s17=False, das=False))

    def test_h17_differences_and_fallbacks(self):
        rules = RuleConfig(s17=False)
        for kind, total, up, action in [
            (HandType.HARD, 11, "A", Action.DOUBLE),
            (HandType.HARD, 15, "A", Action.SURRENDER_OR_HIT),
            (HandType.HARD, 17, "A", Action.SURRENDER_OR_STAND),
            (HandType.PAIR, 8, "A", Action.SURRENDER_OR_SPLIT),
            (HandType.SOFT, 19, "6", Action.DOUBLE_OR_STAND),
            (HandType.HARD, 10, "T", Action.HIT),
        ]:
            self.assertEqual(lookup_for_rules(kind, total, up, rules), action)
        engine = Engine(rules, seed=1)
        up = Card("A", "♠")
        three_card_17 = Hand([Card(r, "♠") for r in ("10", "5", "2")])
        legal = engine.get_legal_actions(three_card_17, 0)
        self.assertEqual(engine.get_correct_action(three_card_17, up, legal), Action.STAND)
        split_eights = Hand([Card("8", "♠")] * 2, is_split=True)
        legal = engine.get_legal_actions(split_eights, 1)
        self.assertEqual(engine.get_correct_action(split_eights, up, legal), Action.SPLIT)

    def test_tray_and_grading(self):
        q = CountQuestion(6, 104, -5)
        self.assertEqual(q.remaining, 4)
        self.assertEqual(q.true_count, -1.25)
        self.assertEqual(grade_question(q, 4, -2), (True, True))
        self.assertEqual(render_tray(q).count("■"), 8)
        for _ in range(20):
            q = make_question(random.Random(_))
            self.assertEqual(q.discarded % 13, 0)
            self.assertGreater(q.remaining, 0)

    def test_mastery_and_drill_storage(self):
        now = datetime.now(timezone.utc)
        item = {"attempts": 10, "correct": 9, "streak": 5,
                "last_seen": (now - timedelta(days=2)).isoformat()}
        self.assertTrue(is_mastered(item))
        self.assertEqual(review_bonus(item, now), 3)
        self.assertEqual(count_band(-1), "<0")
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            store = DrillStatsStore(home / "drill_stats.json")
            for _ in range(10):
                store.record("16 v T", True, elapsed=2.0, mode="deviation")
            report = mastery_report(home)
            self.assertIn("Mastered 1/1", report)
            self.assertIn("2.0s", report)
            answers = iter(["4", "0", "Q"])
            run_true_count_drill(rng=random.Random(1), store=store,
                                 input_fn=lambda _: next(answers), output=lambda _: None)
            self.assertIn("true-count | Deck estimation", store.data["skills"])

    def test_bankroll_reproducibility_and_limits(self):
        ramp = parse_ramp("0:1,2:4")
        self.assertEqual(bet_units(-3, ramp), 1)
        self.assertEqual(bet_units(2, ramp), 4)
        config = SimConfig(bankroll=100, unit=10, table_max=40, rounds=20, trials=4, ramp=ramp)
        self.assertEqual(run_path(config, 42), run_path(config, 42))
        result = run_experiment(config, 42)
        self.assertLessEqual(result["ruin_95_low"], result["ruin_fraction"])
        self.assertGreaterEqual(result["ruin_95_high"], result["ruin_fraction"])
        with self.assertRaises(ValueError):
            run_experiment(SimConfig(trials=1))
        with self.assertRaises(ValueError):
            run_experiment(SimConfig(rules=RuleConfig(das=False)))
        self.assertEqual(run_path(SimConfig(indices=False, rules=RuleConfig(das=False),
                                            rounds=10), 4)["rounds"], 10)

    def test_bankroll_round_payouts(self):
        def play(ranks):
            engine = Engine(RuleConfig(), seed=1)
            engine.shoe.cards = list(reversed([Card(r, "♠") for r in ranks]))
            engine.shoe.cut_position = 0
            return _round(engine, HiLoCounter(), 10, 100, False)
        self.assertEqual(play(["A", "K", "9", "6"]), (15, 10))
        self.assertEqual(play(["10", "6", "A", "K"]), (-10, 10))
        self.assertEqual(play(["5", "6", "6", "10", "10", "5"]), (0, 20))

    def test_index_study_reports_uncertainty(self):
        lines = study("12 v 4", 20, 42)
        self.assertEqual(len(lines), 4)
        self.assertIn("paired SE", lines[-1])


if __name__ == "__main__":
    unittest.main()
