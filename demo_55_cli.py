"""Test CLI 5,5 v 9 scenario."""

import random
from cards import Card
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action, get_strategy_description


def test_55_v_9_cli():
    """Test 5,5 v 9 → split offered, correct play = D."""
    print("\n" + "=" * 60)
    print("CLI TEST: 5,5 v 9")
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
    
    # Verify legal options and the recommended action
    assert Action.SPLIT in legal_actions, "Split is legal for 5,5"
    assert Action.DOUBLE in legal_actions, "Double should be offered"
    assert correct_action == Action.DOUBLE_OR_HIT, "Correct action should be D (as hard 10)"
    
    print("\n✓ Split is legal for 5,5, but hard 10 recommends Double")


if __name__ == '__main__':
    test_55_v_9_cli()
