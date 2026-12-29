"""Single-shoe, scripted basic-strategy consistency simulation."""

import random
import unittest

from engine import Engine
from rules import RuleConfig
from strategy import Action, get_fallback_action, lookup_strategy


def simulate_headless_hands(num_hands: int = 10_000) -> tuple[int, int, int, int]:
    """Play complete rounds with one engine and check every chart decision."""
    engine = Engine(RuleConfig(), random.Random(42))
    hands_played = decisions_checked = mismatches = reshuffles = 0

    while hands_played < num_hands:
        player_hand, dealer_hand, reshuffled = engine.start_round()
        reshuffles += int(reshuffled)
        hands = [player_hand]
        if not player_hand.is_blackjack() and not engine.dealer_peek(dealer_hand):
            split_count = 0
            hand_index = 0
            while hand_index < len(hands):
                hand = hands[hand_index]
                engine.prepare_split_hand(hand)
                while not hand.is_busted() and not hand.surrendered:
                    legal = engine.get_legal_actions(hand, split_count)
                    if not legal:  # Split aces with a non-ace draw auto-stand.
                        break
                    chart_action = lookup_strategy(
                        hand.get_hand_type(), hand.get_strategy_total(), dealer_hand.cards[0].rank,
                        split_available=Action.SPLIT in legal,
                    )
                    expected = get_fallback_action(
                        chart_action,
                        Action.DOUBLE in legal,
                        Action.SURRENDER_OR_HIT in legal,
                    )
                    actual = engine.get_correct_action(hand, dealer_hand.cards[0], legal)
                    decisions_checked += 1
                    if actual != expected:
                        mismatches += 1
                    assert actual == expected, (
                        f"strategy mismatch: {hand} vs {dealer_hand.cards[0]}: "
                        f"engine={actual}, chart+fallback={expected}"
                    )

                    new_hand, should_continue = engine.apply_action(hand, actual, dealer_hand.cards[0])
                    if actual == Action.SPLIT:
                        hands.insert(hand_index + 1, new_hand)
                        split_count += 1
                    if not should_continue:
                        break
                hand_index += 1

            if not all(hand.is_busted() or hand.surrendered for hand in hands):
                dealer_hand = engine.play_dealer(dealer_hand)
                for hand in hands:
                    engine.resolve_hand(hand, dealer_hand)
        hands_played += 1

    return hands_played, decisions_checked, mismatches, reshuffles


class TestHeadlessConsistency(unittest.TestCase):
    def test_ten_thousand_hands_one_shoe(self) -> None:
        hands, decisions, mismatches, reshuffles = simulate_headless_hands()
        print(
            f"Hands played: {hands}\nDecisions checked: {decisions}\n"
            f"Mismatches: {mismatches}\nReshuffles: {reshuffles}"
        )
        self.assertEqual(hands, 10_000)
        self.assertGreater(decisions, 0)
        self.assertEqual(mismatches, 0)
        self.assertGreater(reshuffles, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
