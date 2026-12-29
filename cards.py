"""Card, Deck, and Shoe classes for blackjack simulation."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class Card:
    """A playing card with rank and suit."""
    
    rank: str  # '2'-'10', 'J', 'Q', 'K', 'A'
    suit: str  # '♠', '♥', '♦', '♣'
    
    def __str__(self) -> str:
        return f"{self.rank}{self.suit}"
    
    @property
    def value(self) -> int:
        """Get the numeric value of the card for blackjack."""
        if self.rank == 'A':
            return 11
        if self.rank in ('J', 'Q', 'K'):
            return 10
        return int(self.rank)
    
    @property
    def is_ten(self) -> bool:
        """Check if this card is a 10-value card."""
        return self.value == 10
    
    @property
    def is_ace(self) -> bool:
        """Check if this card is an ace."""
        return self.rank == 'A'


class Deck:
    """A standard 52-card deck."""
    
    RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A']
    SUITS = ['♠', '♥', '♦', '♣']
    
    def __init__(self) -> None:
        """Create a standard 52-card deck."""
        self.cards: List[Card] = [
            Card(rank, suit) for suit in self.SUITS for rank in self.RANKS
        ]
    
    def shuffle(self, rng: random.Random) -> None:
        """Shuffle the deck using Fisher-Yates algorithm."""
        for i in range(len(self.cards) - 1, 0, -1):
            j = rng.randint(0, i)
            self.cards[i], self.cards[j] = self.cards[j], self.cards[i]


class Shoe:
    """A multi-deck shoe with penetration tracking."""
    
    def __init__(self, num_decks: int, penetration: float, rng: random.Random) -> None:
        """
        Initialize a shoe with multiple decks.
        
        Args:
            num_decks: Number of decks in the shoe
            penetration: Penetration ratio (0.0 to 1.0) for cut card placement
            rng: Random number generator for shuffling
        """
        self.num_decks = num_decks
        self.penetration = penetration
        self.rng = rng
        self.cards: List[Card] = []
        self.dealt_cards: List[Card] = []
        self.cut_position = 0
        self._reshuffle()
    
    def _reshuffle(self) -> None:
        """Reshuffle the shoe."""
        # Build the full shoe, then perform one Fisher-Yates shuffle.
        self.cards = [
            Card(rank, suit)
            for _ in range(self.num_decks)
            for suit in Deck.SUITS
            for rank in Deck.RANKS
        ]
        for i in range(len(self.cards) - 1, 0, -1):
            j = self.rng.randint(0, i)
            self.cards[i], self.cards[j] = self.cards[j], self.cards[i]
        
        # Calculate cut card position
        self.cut_position = int(len(self.cards) * (1 - self.penetration))
        self.dealt_cards = []
    
    def deal(self) -> Card:
        """
        Deal a card from the shoe.
        
        Returns:
            The dealt card
            
        Raises:
            ValueError: If the shoe is empty
        """
        if not self.cards:
            raise ValueError("Shoe is empty")
        
        card = self.cards.pop()
        self.dealt_cards.append(card)
        return card
    
    def needs_reshuffle(self) -> bool:
        """Check if the cut card has been reached."""
        return len(self.cards) <= self.cut_position
    
    def reshuffle_if_needed(self) -> bool:
        """
        Reshuffle if cut card is reached.
        
        Returns:
            True if reshuffle occurred, False otherwise
        """
        if self.needs_reshuffle():
            self._reshuffle()
            return True
        return False
    
    def cards_remaining(self) -> int:
        """Get the number of cards remaining in the shoe."""
        return len(self.cards)
    
    def cards_dealt(self) -> int:
        """Get the number of cards dealt from the shoe."""
        return len(self.dealt_cards)
    
    def inject_cards(self, cards: List[Card]) -> None:
        """
        Inject specific cards at the top of the shoe for testing.
        
        Args:
            cards: List of cards to inject (will be dealt in order)
        """
        # Cards are dealt from the end of the list.
        self.cards.extend(reversed(cards))
