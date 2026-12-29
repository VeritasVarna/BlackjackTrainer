"""Tests for visible-card Hi-Lo counting and reveal timing."""

import random
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from cards import Card
from engine import Engine
from hand import Hand
from hi_lo import HI_LO_VALUES, HiLoCounter
from rules import RuleConfig
from stats_store import StatsStore
from trainer import Trainer
from test_support import IsolatedStatsTestCase


class TestHiLoCounter(IsolatedStatsTestCase):
    def test_rank_values_and_face_card_aliases(self):
        for rank in ("2", "3", "4", "5", "6"):
            self.assertEqual(HI_LO_VALUES[rank], 1)
        for rank in ("7", "8", "9"):
            self.assertEqual(HI_LO_VALUES[rank], 0)
        for rank in ("10", "J", "Q", "K", "A"):
            self.assertEqual(HI_LO_VALUES[rank], -1)
        counter = HiLoCounter()
        counter.adjust("T")
        self.assertEqual(counter.running_count, -1)

    def test_true_count_and_floor_convention(self):
        counter = HiLoCounter()
        counter._running_count = 6
        self.assertEqual(counter.true_count(156), 2.0)
        self.assertEqual(counter.tc_int(156), 2)
        counter._running_count = -1
        self.assertEqual(counter.tc_int(156), -1)

    def test_hidden_hole_not_counted_until_blackjack_peek_reveals_once(self):
        engine = Engine(RuleConfig(), random.Random(3))
        counter = HiLoCounter()
        engine.set_card_hook(counter.on_card_dealt)
        engine.set_card_revealed_hook(counter.on_card_revealed)
        cards = [Card("9", "♠"), Card("8", "♥"), Card("A", "♦"), Card("K", "♣")]
        engine.shoe.cards = list(reversed(cards))
        engine.shoe.cut_position = 0

        player, dealer, _ = engine.start_round()
        self.assertEqual(counter.running_count, -1)  # Only the exposed ace counts.
        self.assertEqual(counter.cards_seen, 3)
        self.assertTrue(engine.dealer_peek(dealer))
        self.assertEqual(counter.running_count, -2)
        self.assertEqual(counter.cards_seen, 4)
        self.assertTrue(engine.dealer_peek(dealer))
        self.assertEqual(counter.running_count, -2)
        self.assertEqual(player.value()[0], 17)

    def test_normal_reveal_notified_once(self):
        engine = Engine(RuleConfig(), random.Random(4))
        counter = HiLoCounter()
        engine.set_card_hook(counter.on_card_dealt)
        engine.set_card_revealed_hook(counter.on_card_revealed)
        cards = [Card("2", "♠"), Card("3", "♥"), Card("6", "♦"), Card("5", "♣")]
        engine.shoe.cards = list(reversed(cards))
        engine.shoe.cut_position = 0
        _, dealer, _ = engine.start_round()
        self.assertEqual(counter.running_count, 3)
        self.assertTrue(engine.reveal_hole_card(dealer))
        self.assertFalse(engine.reveal_hole_card(dealer))
        self.assertEqual(counter.running_count, 4)

    def test_player_natural_reveals_hole_card_to_count(self):
        with tempfile.TemporaryDirectory() as temp:
            trainer = Trainer(RuleConfig(), random.Random(4),
                              stats_store=StatsStore(Path(temp) / "stats.json"))
            cards = [Card(rank, "♠") for rank in ("A", "K", "6", "5")]
            trainer.engine.shoe.cards = list(reversed(cards))
            trainer.engine.shoe.cut_position = 0
            with redirect_stdout(StringIO()):
                trainer.play_round()
            self.assertEqual(trainer.count.cards_seen, 4)
            self.assertEqual(trainer.count.running_count, 0)

    def test_reshuffle_resets_count_before_new_visible_cards(self):
        engine = Engine(RuleConfig(), random.Random(5))
        counter = HiLoCounter()
        engine.set_card_hook(counter.on_card_dealt)
        engine.set_card_revealed_hook(counter.on_card_revealed)
        engine.set_reshuffle_hook(counter.on_reshuffle)
        for _ in range(234):
            engine._deal_card()
        self.assertEqual(counter.cards_seen, 234)
        engine.start_round()
        self.assertEqual(counter.cards_seen, 3)

    def test_trainer_count_matches_independent_visible_card_recomputation(self):
        with tempfile.TemporaryDirectory() as temp:
            trainer = Trainer(RuleConfig(), random.Random(8),
                              stats_store=StatsStore(Path(temp) / "stats.json",
                                                     Path(temp) / "decisions.jsonl"))
            visible: list[Card] = []
            revealed: list[Card] = []
            trainer.engine.set_card_hook(
                lambda card: (visible.append(card), trainer.count.on_card_dealt(card)))
            trainer.engine.set_card_revealed_hook(
                lambda card: (revealed.append(card), trainer.count.on_card_revealed(card)))
            ordered = [Card("10", "♠"), Card("7", "♥"), Card("6", "♦"),
                       Card("10", "♣"), Card("2", "♠")]
            trainer.engine.shoe.cards = list(reversed(ordered))
            trainer.engine.shoe.cut_position = 0
            with patch("builtins.input", return_value="S"), redirect_stdout(StringIO()):
                trainer.play_round()
            recomputed_rc = sum(HI_LO_VALUES[card.rank] for card in visible + revealed)
            self.assertEqual(recomputed_rc, trainer.count.running_count)
            self.assertEqual(len(revealed), 1)
            self.assertEqual(trainer._count_summary().split(" | ")[0],
                             f"RC: {recomputed_rc:+d}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
