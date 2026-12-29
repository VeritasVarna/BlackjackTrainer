"""Regression tests for engine rules and deterministic shoe fixtures."""

import random
import unittest

from cards import Card, Shoe
from engine import Engine, Outcome
from hand import Hand
from rules import RuleConfig
from strategy import Action


def hand(*ranks, **kwargs):
    return Hand([Card(rank, "♠") for rank in ranks], **kwargs)


class EngineEdgeTests(unittest.TestCase):
    def test_h17_stands_on_soft_eighteen(self):
        engine = Engine(RuleConfig(s17=False), seed=1)
        dealer = hand("A", "7")
        engine.play_dealer(dealer)
        self.assertEqual(len(dealer.cards), 2)

    def test_h17_hits_soft_seventeen(self):
        engine = Engine(RuleConfig(s17=False), seed=1)
        engine.shoe.inject_cards([Card("4", "♠")])
        dealer = hand("A", "6")
        engine.play_dealer(dealer)
        self.assertEqual(dealer.value(), (21, True))

    def test_das_and_resplit_aces_rules(self):
        engine = Engine(RuleConfig(das=False, resplit_aces=False), seed=1)
        self.assertNotIn(Action.DOUBLE, engine.get_legal_actions(hand("5", "6", is_split=True), 1))
        self.assertIn(Action.DOUBLE, engine.get_legal_actions(hand("5", "6"), 0))
        self.assertEqual(engine.get_legal_actions(hand("A", "A", is_split=True, split_aces=True), 1), [])
        engine.config.resplit_aces = True
        self.assertEqual(engine.get_legal_actions(hand("A", "A", is_split=True, split_aces=True), 1), [Action.SPLIT])

    def test_natural_beats_non_natural_21(self):
        engine = Engine(RuleConfig(), seed=1)
        self.assertEqual(engine.resolve_hand(hand("A", "K"), hand("7", "7", "7")), Outcome.BLACKJACK)
        self.assertEqual(engine.resolve_hand(hand("7", "7", "7"), hand("A", "K")), Outcome.LOSE)
        self.assertEqual(engine.resolve_hand(hand("A", "K"), hand("A", "Q")), Outcome.PUSH)
        self.assertEqual(engine.resolve_hand(hand("A", "K", is_split=True), hand("A", "Q")), Outcome.LOSE)

    def test_injected_cards_are_dealt_first_in_order(self):
        shoe = Shoe(1, 0.75, random.Random(1))
        cards = [Card("A", "♠"), Card("2", "♥")]
        shoe.inject_cards(cards)
        self.assertEqual([shoe.deal(), shoe.deal()], cards)

    def test_play_hand_returns_initial_recommendation(self):
        engine = Engine(RuleConfig(), seed=1)
        result = engine.play_hand(hand("10", "6"), Card("6", "♠"))
        self.assertEqual(result.correct_action, Action.STAND)

    def test_split_cards_are_exposed_only_when_each_hand_is_played(self):
        engine = Engine(RuleConfig(), seed=1)
        engine.shoe.cards = list(reversed([Card(r, "♠") for r in ("2", "3", "4")]))
        exposed = []
        engine.set_card_hook(lambda card: exposed.append(card.rank))
        first = hand("8", "8")
        child, _ = engine.apply_action(first, Action.SPLIT, Card("6", "♣"))
        self.assertEqual(exposed, ["2"])
        self.assertEqual(len(child.cards), 1)
        engine.apply_action(first, Action.HIT, Card("6", "♣"))
        self.assertEqual(exposed, ["2", "3"])
        engine.prepare_split_hand(child)
        engine.prepare_split_hand(child)
        self.assertEqual(exposed, ["2", "3", "4"])
        self.assertEqual([c.rank for c in child.cards], ["8", "4"])
