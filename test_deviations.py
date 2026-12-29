"""Index-play data, shared evaluator, and isolated live recording tests."""

import json
import random
import unittest

from deviations import DEVIATIONS, SURRENDER_INDICES, deviation_action, insurance_recommended
from hand import HandType
from rules import RuleConfig
from stats_store import StatsStore
from strategy import Action, lookup_strategy
from test_support import IsolatedStatsTestCase
from trainer import Trainer
from cards import Card
from test_trainer_transcripts import hand, run_rounds


def _chart_action_for(row):
    spot = row.spot
    if spot.startswith("T,T"):
        return lookup_strategy(HandType.PAIR, 10, spot.split(" v ")[1])
    total, upcard = spot.split(" v ")
    return lookup_strategy(HandType.HARD, int(total), upcard)


class TestDeviationTable(unittest.TestCase):
    def test_all_rows_are_chart_anchored_and_thresholds_are_shared(self):
        full_legal = [Action.HIT, Action.STAND, Action.DOUBLE, Action.SPLIT]
        self.assertEqual(len(DEVIATIONS), 18)
        for row in DEVIATIONS:
            if row.spot == "INSURANCE":
                continue
            self.assertEqual(_chart_action_for(row), row.basic_action, row.spot)
            if row.direction == "high":
                active_tc, inactive_tc = row.index, row.index - 1
            elif row.direction == "below":
                active_tc, inactive_tc = row.index - 1, row.index
            else:
                active_tc, inactive_tc = row.index, row.index + 1
            basic = Action.HIT if row.basic_action == Action.SURRENDER_OR_HIT else row.basic_action
            self.assertEqual(deviation_action(row.spot, active_tc, basic, full_legal),
                             row.deviated_action, row.spot)
            self.assertEqual(deviation_action(row.spot, inactive_tc, basic, full_legal),
                             basic, row.spot)

    def test_late_surrender_indices_take_priority(self):
        legal = [Action.HIT, Action.STAND, Action.SURRENDER_OR_HIT]
        for spot, index in SURRENDER_INDICES.items():
            self.assertEqual(deviation_action(spot, index, Action.HIT, legal),
                             Action.SURRENDER_OR_HIT)
            self.assertEqual(deviation_action(spot, index - 1, Action.HIT, legal), Action.HIT)
        self.assertEqual(deviation_action("16 v 9", 5, Action.SURRENDER_OR_HIT, legal),
                         Action.SURRENDER_OR_HIT)

    def test_insurance_threshold_and_availability_fallbacks(self):
        self.assertFalse(insurance_recommended(2))
        self.assertTrue(insurance_recommended(3))
        self.assertEqual(deviation_action("10 v T", 4, Action.HIT,
                                          [Action.HIT, Action.STAND]), Action.HIT)
        self.assertEqual(deviation_action("T,T v 5", 5, Action.STAND,
                                          [Action.HIT, Action.STAND]), Action.STAND)


class TestLiveDeviationLogging(IsolatedStatsTestCase):
    def test_negative_count_16_v_t_stand_is_miss_and_logged_separately(self):
        store = StatsStore(self._stats_temp.name + "/stats.json",
                           self._stats_temp.name + "/decisions.jsonl")
        trainer = Trainer(RuleConfig(), random.Random(1), stats_store=store,
                          deviations=True, no_color=True, no_bell=True)
        trainer.count._running_count = -1
        trainer.count._cards_seen = 260  # TC=-1 exactly; floor convention applies.
        _, transcript, _ = run_rounds(
            [(hand("10", "6"), hand("10", "6"))], [], ["S"], trainer)
        self.assertIn("✗ MISS", transcript)
        self.assertIn("Correct play: Surrender", transcript)
        self.assertIn("Applying correct play: Surrender", transcript)
        self.assertEqual(trainer.stats.total_decisions, 0)
        self.assertEqual(trainer.deviation_decisions, 1)
        event = json.loads(store.decisions_path.read_text().splitlines()[0])
        self.assertTrue(event["deviations"])
        self.assertEqual(event["tc_int"], -1)
        self.assertEqual(json.loads(store.stats_path.read_text())["lifetime"]["decisions"], 0)

    def test_insurance_miss_applies_index_choice_before_peek(self):
        store = StatsStore(self._stats_temp.name + "/insurance.json",
                           self._stats_temp.name + "/insurance.jsonl")
        trainer = Trainer(RuleConfig(), random.Random(2), stats_store=store,
                          deviations=True, no_color=True, no_bell=True)
        trainer.count._running_count = 18
        trainer.count._cards_seen = 6
        _, transcript, _ = run_rounds(
            [(hand("10", "6"), hand("A", "K"))], [], ["N"], trainer)
        self.assertIn("Insurance? [y/n]: N", transcript)
        self.assertIn("Correct play: Insure", transcript)
        self.assertIn("Applying correct play: Insure", transcript)
        self.assertIn("Insurance won (+1.0)", transcript)
        event = json.loads(store.decisions_path.read_text().splitlines()[0])
        self.assertEqual(event["spot"], "INSURANCE")
        self.assertTrue(event["deviations"])

    def test_automatic_blackjack_does_not_pollute_basic_totals_in_deviation_mode(self):
        store = StatsStore(self._stats_temp.name + "/natural.json",
                           self._stats_temp.name + "/natural.jsonl")
        trainer = Trainer(RuleConfig(), random.Random(3), stats_store=store,
                          deviations=True)
        run_rounds([(hand("A", "K"), hand("6", "10"))], [], [], trainer)
        saved = json.loads(store.stats_path.read_text())
        self.assertEqual(saved["lifetime"]["decisions"], 0)
        self.assertFalse(store.decisions_path.exists())
