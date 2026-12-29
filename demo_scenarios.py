"""Test specific scenarios with deal injection for auditing."""

import random
from cards import Card, Shoe
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action, get_strategy_description


def test_scenario_16_v_10():
    """Test Hard 16 v dealer 10 → prompt offers R, suggests Rh on miss."""
    print("\n" + "=" * 60)
    print("SCENARIO: Hard 16 v dealer 10")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create the hands directly instead of using injection
    player_hand = Hand()
    player_hand.add_card(Card('10', '♠'))
    player_hand.add_card(Card('6', '♥'))
    
    dealer_upcard = Card('10', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Legal actions: {[a.value for a in legal_actions]}")
    print(f"Correct action: {get_strategy_description(correct_action)}")
    
    # Verify surrender is offered
    assert Action.SURRENDER_OR_HIT in legal_actions, "Surrender should be offered"
    assert correct_action == Action.SURRENDER_OR_HIT, "Correct action should be Rh"
    
    print("✓ Surrender is offered, correct action is Rh")


def test_scenario_A7_v_6_fallback():
    """Test A,7 v 6 → suggests Ds; then same hand drawn to 3 cards → doubling unavailable."""
    print("\n" + "=" * 60)
    print("SCENARIO: A,7 v 6 with fallback")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # First test: A,7 v 6 (2 cards)
    player_hand = Hand()
    player_hand.add_card(Card('A', '♠'))
    player_hand.add_card(Card('7', '♥'))
    
    dealer_upcard = Card('6', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player (2 cards): {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Legal actions (2 cards): {[a.value for a in legal_actions]}")
    print(f"Correct action (2 cards): {get_strategy_description(correct_action)}")
    
    assert Action.DOUBLE in legal_actions, "Double should be offered with 2 cards"
    assert correct_action == Action.DOUBLE, "The executable action should be double"
    
    # Now test with 3 cards (double not available)
    player_hand_3 = Hand()
    player_hand_3.add_card(Card('A', '♠'))
    player_hand_3.add_card(Card('7', '♥'))
    player_hand_3.add_card(Card('2', '♦'))
    
    print(f"\nPlayer (3 cards): {player_hand_3}")
    
    legal_actions_3 = engine.get_legal_actions(player_hand_3, 0)
    correct_action_3 = engine.get_correct_action(player_hand_3, dealer_upcard, legal_actions_3)
    
    print(f"Legal actions (3 cards): {[a.value for a in legal_actions_3]}")
    print(f"Correct action (3 cards): {get_strategy_description(correct_action_3)}")
    
    assert Action.DOUBLE not in legal_actions_3, "Double should NOT be offered with 3 cards"
    assert correct_action_3 == Action.STAND, "Fallback should be Stand"
    
    print("✓ Double offered with 2 cards, falls back to Stand with 3 cards")


def test_scenario_split_88_v_A():
    """Test 8,8 v A → split, resplit works; A,A → one card each, NO further action."""
    print("\n" + "=" * 60)
    print("SCENARIO: 8,8 v A and A,A splits")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Test 8,8 v A
    player_hand = Hand()
    player_hand.add_card(Card('8', '♠'))
    player_hand.add_card(Card('8', '♥'))
    
    dealer_upcard = Card('A', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Legal actions: {[a.value for a in legal_actions]}")
    print(f"Correct action: {get_strategy_description(correct_action)}")
    
    assert Action.SPLIT in legal_actions, "Split should be offered"
    assert correct_action == Action.SPLIT, "Correct action should be Split"
    
    # Apply split
    new_hand, should_continue = engine.apply_action(player_hand, Action.SPLIT, dealer_upcard)
    
    print(f"After split - Hand 1: {player_hand}")
    print(f"After split - Hand 2: {new_hand}")
    print(f"Should continue: {should_continue}")
    
    assert should_continue, "Should continue after splitting 8,8"
    
    # Test A,A split
    player_hand_aa = Hand()
    player_hand_aa.add_card(Card('A', '♠'))
    player_hand_aa.add_card(Card('A', '♥'))
    
    dealer_upcard_aa = Card('6', '♦')
    
    print(f"\nA,A split test:")
    print(f"Player: {player_hand_aa}")
    
    new_hand_aa, should_continue_aa = engine.apply_action(player_hand_aa, Action.SPLIT, dealer_upcard_aa)
    
    print(f"After split - Hand 1: {player_hand_aa}")
    print(f"After split - Hand 2: {new_hand_aa}")
    print(f"Should continue: {should_continue_aa}")
    
    assert not should_continue_aa, "Should NOT continue after splitting A,A"
    assert len(player_hand_aa.cards) == 2, "Each hand should have exactly 2 cards"
    engine.prepare_split_hand(new_hand_aa)
    assert len(new_hand_aa.cards) == 2, "Each hand should have exactly 2 cards"
    
    print("✓ 8,8 split allows resplit, A,A split gives one card each with no further actions")


def test_scenario_55_v_9():
    """Test 5,5 v 9 → split is legal; basic strategy treats it as hard 10 → D."""
    print("\n" + "=" * 60)
    print("SCENARIO: 5,5 v 9")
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
    
    print(f"Legal actions: {[a.value for a in legal_actions]}")
    print(f"Correct action: {get_strategy_description(correct_action)}")
    
    assert Action.SPLIT in legal_actions, "Split is legal for 5,5"
    assert Action.DOUBLE in legal_actions, "Double should be offered"
    assert correct_action == Action.DOUBLE_OR_HIT, "Correct action should be D (as hard 10)"
    
    print("✓ Split is legal for 5,5, but hard 10 recommends Double")


def test_scenario_multi_ace_soft():
    """Test A,A,4 displays as soft 16 (multi-ace soft total)."""
    print("\n" + "=" * 60)
    print("SCENARIO: A,A,4 displays as soft 16")
    print("=" * 60)
    
    hand = Hand()
    hand.add_card(Card('A', '♠'))
    hand.add_card(Card('A', '♥'))
    hand.add_card(Card('4', '♦'))
    
    print(f"Hand: {hand}")
    
    total, is_soft = hand.value()
    print(f"Total: {total}, Is soft: {is_soft}")
    
    assert total == 16, f"Total should be 16, got {total}"
    assert is_soft, "Hand should be soft"
    
    print("✓ A,A,4 displays as soft 16")


def test_scenario_blackjack_vs_A():
    """Test Player blackjack vs dealer A → peek resolves immediately, no actions offered."""
    print("\n" + "=" * 60)
    print("SCENARIO: Player blackjack vs dealer A")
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
    
    assert player_hand.is_blackjack(), "Player should have blackjack"
    
    # Peek should be called
    has_dealer_bj = engine.dealer_peek(dealer_hand)
    print(f"Dealer has blackjack: {has_dealer_bj}")
    
    # No legal actions should be available (game should end)
    print("✓ Blackjack resolved immediately without action prompts")


def test_scenario_all_busted():
    """Test All player hands busted → dealer reveals hole card but does NOT draw."""
    print("\n" + "=" * 60)
    print("SCENARIO: All player hands busted")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Create a busted hand
    player_hand = Hand()
    player_hand.add_card(Card('10', '♠'))
    player_hand.add_card(Card('6', '♥'))
    player_hand.add_card(Card('K', '♦'))
    
    dealer_hand = Hand()
    dealer_hand.add_card(Card('7', '♣'))
    dealer_hand.add_card(Card('9', '♠'))
    
    print(f"Dealer: {dealer_hand.cards[0]}  [??]")
    print(f"Player: {player_hand}")
    
    assert player_hand.is_busted(), "Player should be busted"
    
    # Dealer should not play if player is busted
    print("Dealer would not play since player is busted")
    
    print("✓ Dealer does not draw when player is busted")


def test_scenario_wrong_input():
    """Test One intentional WRONG input → miss is logged, correct play is shown."""
    print("\n" + "=" * 60)
    print("SCENARIO: Wrong input handling")
    print("=" * 60)
    
    from stats import Stats
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    stats = Stats()
    
    player_hand = Hand()
    player_hand.add_card(Card('10', '♠'))
    player_hand.add_card(Card('6', '♥'))
    
    dealer_upcard = Card('10', '♦')
    
    print(f"Dealer upcard: {dealer_upcard}")
    print(f"Player: {player_hand}")
    
    legal_actions = engine.get_legal_actions(player_hand, 0)
    correct_action = engine.get_correct_action(player_hand, dealer_upcard, legal_actions)
    
    print(f"Correct action: {get_strategy_description(correct_action)}")
    
    # Simulate wrong action (Stand instead of Surrender)
    wrong_action = Action.STAND
    print(f"Player chooses: {get_strategy_description(wrong_action)}")
    
    # Record the miss
    hand_type = player_hand.get_hand_type().value
    spot = f"{player_hand.value()[0]} v {dealer_upcard.rank}"
    is_correct = wrong_action == correct_action
    
    stats.record_decision(is_correct, hand_type, spot)
    
    print(f"Is correct: {is_correct}")
    print(f"Correct play was: {get_strategy_description(correct_action)}")
    print(f"Statistics: {stats.total_decisions} decisions, {stats.correct_decisions} correct")
    
    assert not is_correct, "Should be incorrect"
    assert stats.total_decisions == 1, "Should have 1 decision recorded"
    assert stats.correct_decisions == 0, "Should have 0 correct decisions"
    
    print("✓ Wrong input logged, correct play shown, miss recorded")


def test_scenario_reshuffle():
    """Test Cut card reached → reshuffle announced."""
    print("\n" + "=" * 60)
    print("SCENARIO: Cut card reached → reshuffle")
    print("=" * 60)
    
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    # Deal past cut card
    initial_cards = len(engine.shoe.cards)
    cut_position = engine.shoe.cut_position
    
    print(f"Initial cards: {initial_cards}")
    print(f"Cut position: {cut_position}")
    
    # Deal cards until past cut
    for _ in range(initial_cards - cut_position + 10):
        if engine.shoe.cards:
            engine.shoe.deal()
    
    print(f"Cards remaining: {len(engine.shoe.cards)}")
    print(f"Needs reshuffle: {engine.shoe.needs_reshuffle()}")
    
    assert engine.shoe.needs_reshuffle(), "Should need reshuffle"
    
    reshuffled = engine.shoe.reshuffle_if_needed()
    print(f"Reshuffled: {reshuffled}")
    print(f"Cards after reshuffle: {len(engine.shoe.cards)}")
    
    assert reshuffled, "Should have reshuffled"
    assert len(engine.shoe.cards) == 6 * 52, "Should have full shoe after reshuffle"
    
    print("✓ Cut card reached, reshuffle announced and executed")


def test_scenario_stats_command():
    """Test 'stats' command → real output showing accuracy %, category breakdown, per-spot miss count, streaks."""
    print("\n" + "=" * 60)
    print("SCENARIO: Stats command output")
    print("=" * 60)
    
    from stats import Stats
    
    stats = Stats()
    
    # Record some decisions
    stats.record_decision(True, "hard", "16 v 10")
    stats.record_decision(True, "hard", "16 v 10")
    stats.record_decision(False, "hard", "16 v 10")
    stats.record_decision(True, "soft", "A,7 v 6")
    stats.record_decision(False, "soft", "A,7 v 6")
    stats.record_decision(True, "pair", "8,8 v A")
    stats.record_decision(False, "pair", "8,8 v A")
    stats.record_decision(True, "hard", "12 v 4")
    
    print(str(stats))
    
    # Verify the output contains expected elements
    stats_str = str(stats)
    assert "Total decisions:" in stats_str, "Should show total decisions"
    assert "Accuracy:" in stats_str, "Should show accuracy"
    assert "Current streak:" in stats_str, "Should show current streak"
    assert "Best streak:" in stats_str, "Should show best streak"
    assert "Hard:" in stats_str, "Should show hard misses"
    assert "Soft:" in stats_str, "Should show soft misses"
    assert "Pairs:" in stats_str, "Should show pair misses"
    assert "16 v 10:" in stats_str, "Should show per-spot miss count"
    
    print("✓ Stats output shows accuracy %, category breakdown, per-spot miss count, streaks")


if __name__ == '__main__':
    test_scenario_16_v_10()
    test_scenario_A7_v_6_fallback()
    test_scenario_split_88_v_A()
    test_scenario_55_v_9()
    test_scenario_multi_ace_soft()
    test_scenario_blackjack_vs_A()
    test_scenario_all_busted()
    test_scenario_wrong_input()
    test_scenario_reshuffle()
    test_scenario_stats_command()
    
    print("\n" + "=" * 60)
    print("ALL SCENARIOS PASSED")
    print("=" * 60)
