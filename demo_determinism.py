"""Test determinism with seeded RNG."""

import random
from cards import Card
from engine import Engine
from rules import RuleConfig


def test_same_seed():
    """Test with the same seed twice; confirm they match."""
    print("\n" + "=" * 60)
    print("DETERMINISM TEST: Same seed twice")
    print("=" * 60)
    
    config = RuleConfig()
    
    # First run with seed 42
    engine1 = Engine(config, random.Random(42))
    player_hand1, dealer_hand1, _ = engine1.start_round()
    
    print("First run (seed 42):")
    print(f"Player: {player_hand1}")
    print(f"Dealer: {dealer_hand1.cards[0]}  [??]")
    
    # Second run with seed 42
    engine2 = Engine(config, random.Random(42))
    player_hand2, dealer_hand2, _ = engine2.start_round()
    
    print("\nSecond run (seed 42):")
    print(f"Player: {player_hand2}")
    print(f"Dealer: {dealer_hand2.cards[0]}  [??]")
    
    # Verify they match
    assert player_hand1.cards[0].rank == player_hand2.cards[0].rank
    assert player_hand1.cards[0].suit == player_hand2.cards[0].suit
    assert player_hand1.cards[1].rank == player_hand2.cards[1].rank
    assert player_hand1.cards[1].suit == player_hand2.cards[1].suit
    assert dealer_hand1.cards[0].rank == dealer_hand2.cards[0].rank
    assert dealer_hand1.cards[0].suit == dealer_hand2.cards[0].suit
    
    print("\n✓ Both runs with seed 42 produce identical hands")


def test_different_seed():
    """Test with a different seed; show it differs."""
    print("\n" + "=" * 60)
    print("DETERMINISM TEST: Different seed")
    print("=" * 60)
    
    config = RuleConfig()
    
    # Run with seed 42
    engine1 = Engine(config, random.Random(42))
    player_hand1, dealer_hand1, _ = engine1.start_round()
    
    print("Run with seed 42:")
    print(f"Player: {player_hand1}")
    print(f"Dealer: {dealer_hand1.cards[0]}  [??]")
    
    # Run with seed 123
    engine2 = Engine(config, random.Random(123))
    player_hand2, dealer_hand2, _ = engine2.start_round()
    
    print("\nRun with seed 123:")
    print(f"Player: {player_hand2}")
    print(f"Dealer: {dealer_hand2.cards[0]}  [??]")
    
    # Verify they differ
    cards_differ = (
        player_hand1.cards[0].rank != player_hand2.cards[0].rank or
        player_hand1.cards[0].suit != player_hand2.cards[0].suit or
        player_hand1.cards[1].rank != player_hand2.cards[1].rank or
        player_hand1.cards[1].suit != player_hand2.cards[1].suit or
        dealer_hand1.cards[0].rank != dealer_hand2.cards[0].rank or
        dealer_hand1.cards[0].suit != dealer_hand2.cards[0].suit
    )
    
    assert cards_differ, "Different seeds should produce different hands"
    
    print("\n✓ Different seeds produce different hands")


if __name__ == '__main__':
    test_same_seed()
    test_different_seed()
    
    print("\n" + "=" * 60)
    print("DETERMINISM TESTS PASSED")
    print("=" * 60)
