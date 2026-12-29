"""Hi-Lo running and true-count calculations for visible shoe cards."""

from __future__ import annotations

import math

from cards import Card


HI_LO_VALUES = {
    **{str(rank): 1 for rank in range(2, 7)},
    **{str(rank): 0 for rank in range(7, 10)},
    "10": -1, "J": -1, "Q": -1, "K": -1, "A": -1,
}


class HiLoCounter:
    """Count exposed cards only; a hidden hole card is added at reveal time."""

    def __init__(self) -> None:
        self.reset()

    @property
    def running_count(self) -> int:
        return self._running_count

    @property
    def cards_seen(self) -> int:
        return self._cards_seen

    def adjust(self, rank: str) -> None:
        """Add one exposed card rank to the count."""
        normalized = "10" if rank in {"T", "10"} else rank
        try:
            value = HI_LO_VALUES[normalized]
        except KeyError as exc:
            raise ValueError(f"unknown card rank: {rank}") from exc
        self._running_count += value
        self._cards_seen += 1

    def on_card_dealt(self, card: Card) -> None:
        self.adjust(card.rank)

    def on_card_revealed(self, card: Card) -> None:
        self.adjust(card.rank)

    def on_reshuffle(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._running_count = 0
        self._cards_seen = 0

    def true_count(self, cards_remaining: float) -> float:
        if cards_remaining <= 0:
            return 0.0
        return self.running_count / (cards_remaining / 52.0)

    def tc_int(self, cards_remaining: float) -> int:
        """Return true count rounded toward negative infinity for decisions."""
        return math.floor(self.true_count(cards_remaining))
