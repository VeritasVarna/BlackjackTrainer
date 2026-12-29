"""Hand class for blackjack hand management."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from cards import Card


class HandType(Enum):
    """Type of hand for strategy lookup."""
    HARD = "hard"
    SOFT = "soft"
    PAIR = "pair"


@dataclass
class Hand:
    """A blackjack hand."""
    
    cards: List[Card] = field(default_factory=list)
    is_split: bool = field(default=False)  # True if this hand resulted from a split
    split_aces: bool = False
    surrendered: bool = False
    
    def add_card(self, card: Card) -> None:
        """Add a card to the hand."""
        self.cards.append(card)
    
    def value(self) -> tuple[int, bool]:
        """
        Calculate the hand value.
        
        Returns:
            Tuple of (total, is_soft) where is_soft indicates if the hand
            contains an ace counted as 11
        """
        total = 0
        aces = 0
        
        for card in self.cards:
            total += card.value
            if card.is_ace:
                aces += 1
        
        # Adjust for aces
        is_soft = aces > 0
        while total > 21 and aces > 0:
            total -= 10
            aces -= 1
            if aces == 0:
                is_soft = False
        
        return total, is_soft
    
    def is_blackjack(self) -> bool:
        """
        Check if this hand is a blackjack.
        
        Returns:
            True if the hand is exactly 21 with 2 cards and not from a split
        """
        if self.is_split:
            return False
        if len(self.cards) != 2:
            return False
        total, _ = self.value()
        return total == 21
    
    def is_busted(self) -> bool:
        """Check if the hand is busted (over 21)."""
        total, _ = self.value()
        return total > 21
    
    def is_pair(self) -> bool:
        """Check for equal ranks or two ten-valued cards."""
        if len(self.cards) != 2:
            return False
        first, second = self.cards
        return first.rank == second.rank or (first.is_ten and second.is_ten)
    
    def can_split(self) -> bool:
        """Check if the hand can be split."""
        return self.is_pair()
    
    def can_double(self) -> bool:
        """Check if the hand can double (exactly 2 cards)."""
        return len(self.cards) == 2
    
    def can_surrender(self) -> bool:
        """Check if the hand can surrender (exactly 2 cards)."""
        return len(self.cards) == 2
    
    def get_hand_type(self) -> HandType:
        """
        Determine the hand type for strategy lookup.
        
        Returns:
            The hand type (HARD, SOFT, or PAIR)
        """
        if self.is_pair():
            return HandType.PAIR
        
        total, is_soft = self.value()
        if is_soft:
            return HandType.SOFT
        
        return HandType.HARD
    
    def get_strategy_total(self) -> int:
        """
        Get the total used for strategy lookup.
        
        Returns:
            The hand total for strategy chart lookup
        """
        total, is_soft = self.value()
        
        if self.is_pair():
            # For pairs, use the rank value
            return self.cards[0].value
        
        if is_soft:
            # For soft hands, return the soft total (e.g., A,7 = 18)
            return total
        
        return total
    
    def __str__(self) -> str:
        """String representation of the hand."""
        if not self.cards:
            return "Empty"
        
        card_str = ", ".join(str(card) for card in self.cards)
        total, is_soft = self.value()
        
        if is_soft:
            return f"{card_str} = soft {total}"
        return f"{card_str} = {total}"
