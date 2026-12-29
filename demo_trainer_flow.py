"""Test the trainer flow programmatically without user input."""

import random
from io import StringIO
import sys

from cards import Card
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action


def test_engine_flow():
    """Test the engine can handle a complete game flow."""
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Start round
    player_hand, dealer_hand, reshuffled = engine.start_round()
    
    print(f"Player hand: {player_hand}")
    print(f"Dealer hand: {dealer_hand.cards[0]} (hole card hidden)")
    
    # Check for blackjacks
    if player_hand.is_blackjack():
        print("Player has blackjack!")
        return
    
    if engine.dealer_peek(dealer_hand):
        print("Dealer has blackjack!")
        return
    
    # Get legal actions
    legal_actions = engine.get_legal_actions(player_hand, 0)
    print(f"Legal actions: {[a.value for a in legal_actions]}")
    
    # Get correct action
    correct_action = engine.get_correct_action(player_hand, dealer_hand.cards[0], legal_actions)
    print(f"Correct action: {correct_action.value}")
    
    # Apply the correct action automatically
    if correct_action == Action.STAND:
        engine.apply_action(player_hand, Action.STAND, dealer_hand.cards[0])
        print("Player stands")
    elif correct_action == Action.HIT:
        engine.apply_action(player_hand, Action.HIT, dealer_hand.cards[0])
        print(f"Player hits: {player_hand}")
    
    # Play dealer if player didn't bust
    if not player_hand.is_busted():
        completed_dealer = engine.play_dealer(dealer_hand)
        print(f"Dealer final: {completed_dealer}")
        
        outcome = engine.resolve_hand(player_hand, completed_dealer)
        print(f"Outcome: {outcome.value}")
    else:
        print("Player busted")


def test_seeded_consistency():
    """Test that seeded RNG produces consistent results."""
    config = RuleConfig()
    
    # Create two engines with same seed
    engine1 = Engine(config, random.Random(123))
    engine2 = Engine(config, random.Random(123))
    
    # Deal 5 cards from each
    cards1 = [engine1.shoe.deal() for _ in range(5)]
    cards2 = [engine2.shoe.deal() for _ in range(5)]
    
    # Verify they match
    for i, (c1, c2) in enumerate(zip(cards1, cards2)):
        assert c1.rank == c2.rank, f"Card {i} rank mismatch: {c1.rank} vs {c2.rank}"
        assert c1.suit == c2.suit, f"Card {i} suit mismatch: {c1.suit} vs {c2.suit}"
    
    print("✓ Seeded RNG produces consistent results")


def test_split_aces():
    """Test split aces get one card each."""
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create a pair of aces
    hand = Hand()
    hand.add_card(Card('A', '♠'))
    hand.add_card(Card('A', '♥'))
    
    dealer_upcard = Card('7', '♦')
    
    # Apply split
    new_hand, should_continue = engine.apply_action(hand, Action.SPLIT, dealer_upcard)
    
    print(f"Original hand after split: {hand}")
    print(f"New hand: {new_hand}")
    print(f"Should continue: {should_continue}")
    
    # Verify split aces get no further actions
    assert not should_continue, "Split aces should not allow further actions"
    assert len(hand.cards) == 2, "Original hand should have 2 cards"
    assert len(new_hand.cards) == 1, "Second hand waits for its turn"
    engine.prepare_split_hand(new_hand)
    assert len(new_hand.cards) == 2, "New hand should have 2 cards"
    
    print("✓ Split aces work correctly")


if __name__ == '__main__':
    print("Testing engine flow...")
    test_engine_flow()
    print()
    
    print("Testing seeded consistency...")
    test_seeded_consistency()
    print()
    
    print("Testing split aces...")
    test_split_aces()
    print()
    
    print("All tests passed!")
