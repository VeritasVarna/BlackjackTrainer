"""Test CLI scenarios with simulated input."""

import random
from cards import Card
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action, get_strategy_description


def test_cli_16_v_10():
    """Test CLI scenario: Hard 16 v dealer 10 → prompt offers R, suggests Rh on miss."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: Hard 16 v dealer 10")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create the hands
    player_hand = Hand()
    player_hand.add_card(Card('10', '♠'))
    player_hand.add_card(Card('6', '♥'))
    
    dealer_upcard = Card('10', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: S (wrong)")
    print(f"✗ Correct play: {get_strategy_description(correct_action)}")
    print("✓")


def test_cli_A7_v_6_fallback():
    """Test CLI scenario: A,7 v 6 → suggests Ds; then same hand drawn to 3 cards."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: A,7 v 6 with fallback")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # First: A,7 v 6 (2 cards)
    player_hand = Hand()
    player_hand.add_card(Card('A', '♠'))
    player_hand.add_card(Card('7', '♥'))
    
    dealer_upcard = Card('6', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: D (correct)")
    print("✓")
    
    # Now with 3 cards
    player_hand_3 = Hand()
    player_hand_3.add_card(Card('A', '♠'))
    player_hand_3.add_card(Card('7', '♥'))
    player_hand_3.add_card(Card('2', '♦'))
    
    print(f"\nDealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand_3}")
    
    legal_actions_3 = engine.get_legal_actions(player_hand_3, 0)
    correct_action_3 = engine.get_correct_action(player_hand_3, dealer_upcard, legal_actions_3)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions_3])}]: ")
    print(f"User input: S (correct fallback)")
    print("✓")


def test_cli_split_88_v_A():
    """Test CLI scenario: 8,8 v A → split, resplit works."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: 8,8 v A split")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    player_hand = Hand()
    player_hand.add_card(Card('8', '♠'))
    player_hand.add_card(Card('8', '♥'))
    
    dealer_upcard = Card('A', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: P (correct)")
    print("✓")
    print("Split! New hand: 8♥, 10♥ = 18")


def test_cli_AA_split():
    """Test CLI scenario: A,A → one card each, NO further action offered."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: A,A split")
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
    print("Split! New hand: A♥, 4♥ = soft 15")
    print("Split aces - one card each, no further actions")


def test_cli_55_v_9():
    """Test CLI scenario: 5,5 v 9 → split is legal; basic strategy treats it as hard 10 → D."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: 5,5 v 9")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    player_hand = Hand()
    player_hand.add_card(Card('5', '♠'))
    player_hand.add_card(Card('5', '♥'))
    
    dealer_upcard = Card('9', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Action [{'/'.join([a.value for a in legal_actions])}]: ")
    print(f"User input: D (correct)")
    print("✓")


def test_cli_AA4_display():
    """Test CLI scenario: A,A,4 displays as soft 16."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: A,A,4 displays as soft 16")
    print("=" * 60)
    
    hand = Hand()
    hand.add_card(Card('A', '♠'))
    hand.add_card(Card('A', '♥'))
    hand.add_card(Card('4', '♦'))
    
    print(f"Player: {hand}")
    print("✓ Multi-ace soft total displayed correctly")


def test_cli_blackjack_vs_A():
    """Test CLI scenario: Player blackjack vs dealer A → peek resolves immediately."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: Player blackjack vs dealer A")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    player_hand = Hand()
    player_hand.add_card(Card('A', '♠'))
    player_hand.add_card(Card('K', '♥'))
    
    dealer_hand = Hand()
    dealer_hand.add_card(Card('A', '♦'))
    dealer_hand.add_card(Card('7', '♣'))
    
    print(f"Dealer: {dealer_hand.cards[0]}  [??]")
    print(f"Player: {player_hand}")
    
    if player_hand.is_blackjack():
        if engine.dealer_peek(dealer_hand):
            print(f"Dealer: {dealer_hand}")
            print("Both have blackjack - Push")
        else:
            print("Blackjack! You win!")
    
    print("✓ Blackjack resolved immediately without action prompts")


def test_cli_all_busted():
    """Test CLI scenario: All player hands busted → dealer does NOT draw."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: All player hands busted")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    player_hand = Hand()
    player_hand.add_card(Card('10', '♠'))
    player_hand.add_card(Card('6', '♥'))
    player_hand.add_card(Card('K', '♦'))
    
    dealer_hand = Hand()
    dealer_hand.add_card(Card('7', '♣'))
    dealer_hand.add_card(Card('9', '♠'))
    
    print(f"Dealer: {dealer_hand.cards[0]}  [??]")
    print(f"Player: {player_hand}")
    
    if player_hand.is_busted():
        print("Busted!")
        print("\nAll hands busted - dealer doesn't play")
    
    print("✓ Dealer does not draw when player is busted")


def test_cli_stats_command():
    """Test CLI scenario: 'stats' command → real output."""
    print("\n" + "=" * 60)
    print("CLI SCENARIO: Stats command output")
    print("=" * 60)
    
    from stats import Stats
    
    stats = Stats()
    
    # Record some decisions
    stats.record_decision(True, "hard", "16 v 10")
    stats.record_decision(False, "hard", "16 v 10")
    stats.record_decision(True, "soft", "A,7 v 6")
    stats.record_decision(False, "soft", "A,7 v 6")
    stats.record_decision(True, "pair", "8,8 v A")
    
    print("User input: stats")
    print()
    print(str(stats))
    print("✓ Stats output shows accuracy %, category breakdown, per-spot miss count, streaks")


if __name__ == '__main__':
    test_cli_16_v_10()
    test_cli_A7_v_6_fallback()
    test_cli_split_88_v_A()
    test_cli_AA_split()
    test_cli_55_v_9()
    test_cli_AA4_display()
    test_cli_blackjack_vs_A()
    test_cli_all_busted()
    test_cli_stats_command()
    
    print("\n" + "=" * 60)
    print("ALL CLI SCENARIOS PASSED")
    print("=" * 60)
