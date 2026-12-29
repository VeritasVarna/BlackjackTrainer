"""Demo script to show the trainer working with automated input."""

import random
from cards import Card
from engine import Engine
from hand import Hand
from rules import RuleConfig
from strategy import Action, get_strategy_description


def demo_round():
    """Run a demo round with automated correct plays."""
    config = RuleConfig()
    engine = Engine(config, random.Random(42))
    
    print("=" * 50)
    print("BLACKJACK BASIC STRATEGY TRAINER - DEMO")
    print("=" * 50)
    print(f"Rules: {config.num_decks} decks, S17, DAS, Late Surrender")
    print("=" * 50)
    print()
    
    # Start round
    player_hand, dealer_hand, reshuffled = engine.start_round()
    
    if reshuffled:
        print("Shoe reshuffled!")
        print()
    
    print(f"Dealer: {dealer_hand.cards[0]}  [??]")
    print(f"Player: {player_hand}")
    print()
    
    # Check for blackjacks
    if player_hand.is_blackjack():
        if engine.dealer_peek(dealer_hand):
            print(f"Dealer: {dealer_hand}")
            print("Both have blackjack - Push")
        else:
            print("Blackjack! You win!")
        return
    
    if engine.dealer_peek(dealer_hand):
        print(f"Dealer: {dealer_hand}")
        print("Dealer has blackjack - You lose")
        return
    
    # Play every player hand, inserting split children immediately after parents.
    print("Playing with correct basic strategy:")
    print()
    player_hands = [player_hand]
    hand_index = split_count = 0
    while hand_index < len(player_hands):
        hand = player_hands[hand_index]
        engine.prepare_split_hand(hand)
        while not hand.is_busted() and not hand.surrendered:
            if hand.split_aces and len(hand.cards) == 2 and not (
                hand.is_pair() and hand.cards[0].is_ace
            ):
                break
            legal_actions = engine.get_legal_actions(hand, split_count)
            if not legal_actions:
                break
            correct_action = engine.get_correct_action(
                hand, dealer_hand.cards[0], legal_actions
            )
            print(f"Hand {hand_index + 1}: {hand}")
            print(f"Dealer upcard: {dealer_hand.cards[0]}")
            print(f"Correct action: {get_strategy_description(correct_action)}")
            new_hand, should_continue = engine.apply_action(
                hand, correct_action, dealer_hand.cards[0]
            )
            if correct_action == Action.SURRENDER_OR_HIT:
                print("Result: Surrendered")
                break
            if new_hand is not None:
                player_hands.insert(hand_index + 1, new_hand)
                split_count += 1
                print(f"Result: Split! Hand {hand_index + 1}: {hand}; new hand: {new_hand}")
                if hand.split_aces:
                    print("Split aces - one card each; resplit only a drawn ace")
            elif correct_action in (Action.STAND, Action.DOUBLE) or not should_continue:
                break
            print()
        hand_index += 1

    if all(hand.is_busted() or hand.surrendered for hand in player_hands):
        print(f"\nDealer reveals: {dealer_hand}")
        print("All hands busted or surrendered - dealer doesn't draw")
        return

    print(f"\nDealer reveals: {dealer_hand}")
    completed_dealer = engine.play_dealer(dealer_hand)
    print(f"Dealer final: {completed_dealer}")
    for index, hand in enumerate(player_hands, start=1):
        outcome = engine.resolve_hand(hand, completed_dealer)
        print(f"Hand {index}: {hand.value()[0]} - {outcome.value}")


if __name__ == '__main__':
    demo_round()
