"""Game engine for blackjack simulation."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, List, Optional

from cards import Card, Shoe
from hand import Hand, HandType
from rules import RuleConfig
from strategy import Action, get_fallback_action, lookup_for_rules


class Outcome(Enum):
    """Possible hand outcomes."""
    WIN = "Win"
    LOSE = "Lose"
    PUSH = "Push"
    BLACKJACK = "Blackjack"
    SURRENDER = "Surrender"


@dataclass
class HandResult:
    """Result of a single hand."""
    
    hand: Hand
    outcome: Outcome
    dealer_hand: Optional[Hand] = None
    correct_action: Optional[Action] = None
    player_action: Optional[Action] = None
    was_correct: bool = True


@dataclass
class GameResult:
    """Result of a complete game round."""
    
    hand_results: List[HandResult]
    dealer_blackjack: bool = False
    player_blackjack: bool = False
    reshuffled: bool = False


class Engine:
    """Blackjack game engine."""
    
    def __init__(
        self,
        config: RuleConfig,
        rng: Optional[random.Random] = None,
        seed: Optional[int] = None
    ) -> None:
        """
        Initialize the game engine.
        
        Args:
            config: Game rule configuration
            rng: Random number generator (if None, creates one with seed)
            seed: Seed for RNG (only used if rng is None)
        """
        if config.composition_dependent and config.num_decks != 6:
            raise ValueError("composition exceptions require six decks")
        self.config = config
        self.rng = rng if rng is not None else random.Random(seed)
        self.shoe = Shoe(config.num_decks, config.penetration, self.rng)
        self.card_hook: Optional[Callable[[Card], None]] = None
        self.card_revealed_hook: Optional[Callable[[Card], None]] = None
        self.reshuffle_hook: Optional[Callable[[], None]] = None
        self.dealt_history: List[Card] = []
        self._revealed_hole_hand_ids: set[int] = set()
        self._dealing_hidden_card = False
    
    def set_card_hook(self, hook: Callable[[Card], None]) -> None:
        """
        Set a callback function that is called whenever a card is dealt.
        
        Args:
            hook: Function that takes a Card and returns None
        """
        self.card_hook = hook

    def set_card_revealed_hook(self, hook: Callable[[Card], None]) -> None:
        """Set a callback for cards first exposed after being dealt face-down."""
        self.card_revealed_hook = hook

    def set_reshuffle_hook(self, hook: Callable[[], None]) -> None:
        """Set a callback for cut-card reshuffles."""
        self.reshuffle_hook = hook
    
    def _deal_card(self) -> Card:
        """
        Deal a card from the shoe and trigger the hook if set.
        
        Returns:
            The dealt card
        """
        card = self.shoe.deal()
        self.dealt_history.append(card)
        if not getattr(self, "_dealing_hidden_card", False) and self.card_hook:
            self.card_hook(card)
        return card

    def reveal_hole_card(self, dealer_hand: Hand) -> bool:
        """Expose a dealer hole card once and notify observational listeners."""
        if len(dealer_hand.cards) < 2:
            return False
        hand_id = id(dealer_hand)
        revealed_hands = getattr(self, "_revealed_hole_hand_ids", None)
        if revealed_hands is None:
            revealed_hands = self._revealed_hole_hand_ids = set()
        if hand_id in revealed_hands:
            return False
        revealed_hands.add(hand_id)
        reveal_hook = getattr(self, "card_revealed_hook", None)
        if reveal_hook:
            reveal_hook(dealer_hand.cards[1])
        return True
    
    def start_round(self) -> tuple[Hand, Hand, bool]:
        """
        Start a new round by dealing initial cards.
        
        Returns:
            Tuple of (player_hand, dealer_hand, reshuffled)
        """
        reshuffled = self.shoe.reshuffle_if_needed()
        self._revealed_hole_hand_ids.clear()
        if reshuffled:
            self.dealt_history.clear()
            if self.reshuffle_hook:
                self.reshuffle_hook()
        
        # Deal player cards
        player_hand = Hand()
        player_hand.add_card(self._deal_card())
        player_hand.add_card(self._deal_card())
        
        # Deal dealer cards
        dealer_hand = Hand()
        dealer_hand.add_card(self._deal_card())  # Upcard
        self._dealing_hidden_card = True
        try:
            dealer_hand.add_card(self._deal_card())  # Hole card
        finally:
            self._dealing_hidden_card = False
        
        return player_hand, dealer_hand, reshuffled
    
    def dealer_peek(self, dealer_hand: Hand) -> bool:
        """
        Check if dealer has blackjack (peek on A or 10 upcard).
        
        Args:
            dealer_hand: The dealer's hand
            
        Returns:
            True if dealer has blackjack
        """
        if not dealer_hand.cards[0].is_ace and not dealer_hand.cards[0].is_ten:
            return False
        has_blackjack = dealer_hand.is_blackjack()
        if has_blackjack:
            self.reveal_hole_card(dealer_hand)
        return has_blackjack
    
    def play_hand(
        self,
        player_hand: Hand,
        dealer_upcard: Card,
        split_count: int = 0
    ) -> HandResult:
        """
        Play a single player hand against the dealer.
        
        Args:
            player_hand: The player's hand
            dealer_upcard: The dealer's upcard
            split_count: Number of times this hand has been split
            
        Returns:
            HandResult with the outcome
        """
        result = HandResult(hand=player_hand, outcome=Outcome.LOSE)
        
        # Check for blackjack on initial deal
        if not player_hand.is_split and player_hand.is_blackjack():
            result.outcome = Outcome.BLACKJACK
            return result
        
        # Play the hand
        while not player_hand.is_busted():
            # Get legal actions
            legal_actions = self.get_legal_actions(player_hand, split_count)
            
            # In training mode, the UI will provide the action
            # For now, we return the hand with legal actions for the UI to handle
            result.correct_action = self.get_correct_action(
                player_hand, dealer_upcard, legal_actions
            )
            break
        
        return result
    
    def get_legal_actions(self, hand: Hand, split_count: int) -> List[Action]:
        """
        Get the legal actions for a hand.
        
        Args:
            hand: The player's hand
            split_count: Number of times this hand has been split
            
        Returns:
            List of legal actions
        """
        actions = [Action.HIT, Action.STAND]

        if hand.split_aces and len(hand.cards) == 2:
            if (self.config.resplit_aces and hand.is_pair()
                    and hand.cards[0].is_ace and split_count < 3):
                return [Action.SPLIT]
            return []
        
        if hand.can_double() and (not hand.is_split or self.config.das):
            actions.append(Action.DOUBLE)
        
        matching_tens = (self.config.split_tens_by_value or len(hand.cards) != 2
                         or hand.cards[0].rank == hand.cards[1].rank)
        if hand.can_split() and matching_tens and split_count < 3:  # Max 4 hands
            actions.append(Action.SPLIT)
        
        if hand.can_surrender() and self.config.surrender and not hand.is_split:
            actions.append(Action.SURRENDER_OR_HIT)
        
        return actions
    
    def get_correct_action(
        self,
        hand: Hand,
        dealer_upcard: Card,
        legal_actions: List[Action]
    ) -> Action:
        """
        Get the correct basic strategy action.
        
        Args:
            hand: The player's hand
            dealer_upcard: The dealer's upcard
            legal_actions: List of legal actions
            
        Returns:
            The correct action
        """
        hand_type = hand.get_hand_type()
        total = hand.get_strategy_total()
        upcard_rank = dealer_upcard.rank
        
        split_available = Action.SPLIT in legal_actions
        if hand_type == HandType.PAIR and not split_available and hand.cards[0].is_ace:
            if hand.split_aces:
                return Action.STAND
            # An unsplittable original A,A is a soft 12.
            hand_type = HandType.SOFT
            total = hand.value()[0]
        strategy_action = lookup_for_rules(
            hand_type, total, upcard_rank, self.config, split_available=split_available
        )
        # Six-deck initial-hand exceptions from composition-dependent returns.
        if self.config.composition_dependent:
            if self.config.num_decks != 6:
                raise ValueError("composition exceptions require six decks")
            if not hand.is_split and len(hand.cards) == 2:
                values = sorted(card.value for card in hand.cards)
                if values == [7, 8] and dealer_upcard.is_ten:
                    strategy_action = Action.HIT
                elif self.config.s17 and values == [2, 10] and upcard_rank == "4":
                    strategy_action = Action.HIT
        
        # Apply fallbacks based on what's available
        can_double = Action.DOUBLE in legal_actions
        can_surrender = Action.SURRENDER_OR_HIT in legal_actions
        
        return get_fallback_action(strategy_action, can_double, can_surrender)
    
    def apply_action(
        self,
        hand: Hand,
        action: Action,
        dealer_upcard: Card
    ) -> tuple[Optional[Hand], bool]:
        """
        Apply an action to a hand.
        
        Args:
            hand: The player's hand
            action: The action to apply
            dealer_upcard: The dealer's upcard
            
        Returns:
            Tuple of (new_hand if split, should_continue)
        """
        if action == Action.HIT:
            hand.add_card(self._deal_card())
            return None, not hand.is_busted()
        
        if action == Action.STAND:
            return None, False
        
        if action == Action.DOUBLE:
            hand.add_card(self._deal_card())
            return None, False
        
        if action == Action.SURRENDER_OR_HIT:
            hand.surrendered = True
            return None, False
        
        if action == Action.SPLIT:
            # Split the hand
            card1 = hand.cards[0]
            card2 = hand.cards[1]
            
            # Update the original hand to be the first split hand
            hand.cards = [card1]
            hand.is_split = True
            
            # Create the second split hand
            new_hand = Hand(is_split=True, split_aces=card1.is_ace)
            new_hand.add_card(card2)
            hand.split_aces = card1.is_ace
            
            # Deal to the active hand. The child receives its card when played.
            hand.add_card(self._deal_card())
            
            # Special case: split aces get only one card each
            if card1.is_ace:
                return new_hand, False  # The active split ace gets one card.
            
            return new_hand, True  # Return second hand, continue with first
        
        return None, False

    def prepare_split_hand(self, hand: Hand) -> None:
        """Deal the second card when a queued split hand becomes active."""
        if hand.is_split and len(hand.cards) == 1:
            hand.add_card(self._deal_card())
    
    def play_dealer(self, dealer_hand: Hand) -> Hand:
        """
        Play the dealer's hand.
        
        Args:
            dealer_hand: The dealer's hand
            
        Returns:
            The completed dealer hand
        """
        self.reveal_hole_card(dealer_hand)
        while True:
            total, is_soft = dealer_hand.value()
            
            # H17 hits only soft 17; every 18 or higher stands.
            if total > 17 or (total == 17 and (self.config.s17 or not is_soft)):
                break
            
            # Hit
            dealer_hand.add_card(self._deal_card())
        
        return dealer_hand
    
    def resolve_hand(
        self,
        player_hand: Hand,
        dealer_hand: Hand,
        surrendered: bool = False
    ) -> Outcome:
        """
        Resolve a hand against the dealer.
        
        Args:
            player_hand: The player's hand
            dealer_hand: The dealer's hand
            surrendered: Whether the player surrendered
            
        Returns:
            The outcome of the hand
        """
        if surrendered or player_hand.surrendered:
            return Outcome.SURRENDER
        
        if player_hand.is_busted():
            return Outcome.LOSE

        if player_hand.is_blackjack():
            return Outcome.PUSH if dealer_hand.is_blackjack() else Outcome.BLACKJACK
        if dealer_hand.is_blackjack():
            return Outcome.LOSE
        
        player_total, _ = player_hand.value()
        dealer_total, _ = dealer_hand.value()
        
        if dealer_hand.is_busted():
            return Outcome.WIN
        
        if player_total > dealer_total:
            return Outcome.WIN
        
        if player_total < dealer_total:
            return Outcome.LOSE
        
        return Outcome.PUSH
