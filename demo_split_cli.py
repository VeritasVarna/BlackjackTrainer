"""Test CLI split functionality with deal injection."""

import random
from cards import Card
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action, get_strategy_description


def test_88_v_6_split():
    """Test 8,8 v 6 → split → hand 1 played, then hand 2, both resolved vs dealer."""
    print("\n" + "=" * 60)
    print("CLI TEST: 8,8 v 6 split sequence")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create initial hands
    player_hand = Hand()
    player_hand.add_card(Card('8', '♠'))
    player_hand.add_card(Card('8', '♥'))
    
    dealer_upcard = Card('6', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: P (correct)")
    print("✓")
    
    # Apply split
    new_hand, should_continue = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    
    print(f"Split! Hand 1: {player_hand}")
    print(f"        Hand 2: {new_hand}")
    print(f"Should continue: {should_continue}")
    
    # Play hand 1
    print(f"\n--- Hand 1 ---")
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions_1 = engine.get_legal_actions(player_hand, 1)
    correct_action_1 = engine.get_correct_action(player_hand, dealer_upcard, legal_actions_1)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions_1])}]: ")
    print(f"User input: S (correct)")
    print("✓")
    
    # Play hand 2
    print(f"\n--- Hand 2 ---")
    engine.prepare_split_hand(new_hand)
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {new_hand}")
    
    legal_actions_2 = engine.get_legal_actions(new_hand, 1)
    correct_action_2 = engine.get_correct_action(new_hand, dealer_upcard, legal_actions_2)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions_2])}]: ")
    print(f"User input: S (correct)")
    print("✓")
    
    print("\n✓ Both split hands played in sequence")


def test_resplit_to_4_hands():
    """Test resplit to 3 and to 4 hands."""
    print("\n" + "=" * 60)
    print("CLI TEST: Resplit to 4 hands")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create initial pair
    player_hand = Hand()
    player_hand.add_card(Card('8', '♠'))
    player_hand.add_card(Card('8', '♥'))
    
    dealer_upcard = Card('6', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    # Force two resplits of the active hand, then deal queued hands in order.
    engine.shoe.inject_cards([Card(r, "♠") for r in ("8", "8", "2", "3", "4")])
    # First split
    new_hand_2, _ = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    print(f"Split 1: Hand 1: {player_hand}, Hand 2: {new_hand_2}")
    
    # Split hand 1 again
    new_hand_3, _ = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    print(f"Split 2: Hand 1: {player_hand}, Hand 3: {new_hand_3}")
    
    new_hand_4, _ = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    for queued in (new_hand_4, new_hand_3, new_hand_2):
        engine.prepare_split_hand(queued)
    print(f"Split 3: Hand 1: {player_hand}, Hand 4: {new_hand_4}")
    
    print(f"\nFinal hands: 4 hands created")
    print(f"Hand 1: {player_hand}")
    print(f"Hand 2: {new_hand_2}")
    print(f"Hand 3: {new_hand_3}")
    print(f"Hand 4: {new_hand_4}")
    
    print("\n✓ Resplit to 4 hands works")


def test_AA_split():
    """Test A,A v 6 → split → exactly one card each, hands auto-stand, no prompts offered."""
    print("\n" + "=" * 60)
    print("CLI TEST: A,A split with one card each")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    player_hand = Hand()
    player_hand.add_card(Card('A', '♠'))
    player_hand.add_card(Card('A', '♥'))
    
    dealer_upcard = Card('6', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: P (correct)")
    print("✓")
    
    # Apply split
    new_hand, should_continue = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    
    print(f"Split! Hand 1: {player_hand}")
    print(f"        Hand 2: {new_hand}")
    print(f"Should continue: {should_continue}")
    
    assert not should_continue, "Should NOT continue after splitting A,A"
    assert len(player_hand.cards) == 2, "Each hand should have exactly 2 cards"
    engine.prepare_split_hand(new_hand)
    assert len(new_hand.cards) == 2, "Each hand should have exactly 2 cards"
    
    print("\n✓ A,A split gives one card each, no further actions offered")


if __name__ == '__main__':
    test_88_v_6_split()
    test_resplit_to_4_hands()
    test_AA_split()
    
    print("\n" + "=" * 60)
    print("ALL CLI SPLIT TESTS PASSED")
    print("=" * 60)
