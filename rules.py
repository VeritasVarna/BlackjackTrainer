"""Game rules configuration for blackjack."""

from dataclasses import dataclass


@dataclass
class RuleConfig:
    """Engine settings. Strategy support is checked by lookup_for_rules."""
    num_decks: int = 6
    s17: bool = True
    das: bool = True
    surrender: bool = True
    resplit_aces: bool = True
    penetration: float = 0.75
    split_tens_by_value: bool = True
    composition_dependent: bool = False
