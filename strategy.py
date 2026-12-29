"""Basic strategy lookup tables for blackjack.

This module contains pure data lookup tables for basic strategy.
The strategy is valid for: 6 decks, S17, DAS, late surrender, resplit aces.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Tuple

from hand import HandType
from rules import RuleConfig


class Action(Enum):
    """Possible player actions."""
    HIT = "H"
    STAND = "S"
    DOUBLE = "D"
    DOUBLE_OR_HIT = "D"  # Enum alias of DOUBLE; availability selects the fallback.
    DOUBLE_OR_STAND = "Ds"  # Double, else stand
    SPLIT = "P"
    SURRENDER_OR_HIT = "Rh"  # Surrender, else hit
    SURRENDER_OR_STAND = "Rs"  # Surrender, else stand
    SURRENDER_OR_SPLIT = "Rp"  # Surrender, else split


# Dealer upcard indices: 2, 3, 4, 5, 6, 7, 8, 9, 10, A
UPCARD_ORDER = ['2', '3', '4', '5', '6', '7', '8', '9', 'T', 'A']


# Hard totals strategy
# Format: {total: [action for 2, 3, 4, 5, 6, 7, 8, 9, T, A]}
HARD_TOTALS: Dict[int, list[Action]] = {
    21: [Action.STAND] * 10,
    20: [Action.STAND] * 10,
    19: [Action.STAND] * 10,
    18: [Action.STAND] * 10,
    17: [Action.STAND] * 10,
    16: [Action.STAND, Action.STAND, Action.STAND, Action.STAND, Action.STAND,
         Action.HIT, Action.HIT, Action.SURRENDER_OR_HIT, Action.SURRENDER_OR_HIT,
         Action.SURRENDER_OR_HIT],
    15: [Action.STAND, Action.STAND, Action.STAND, Action.STAND, Action.STAND,
         Action.HIT, Action.HIT, Action.HIT, Action.SURRENDER_OR_HIT, Action.HIT],
    14: [Action.STAND, Action.STAND, Action.STAND, Action.STAND, Action.STAND,
         Action.HIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],
    13: [Action.STAND, Action.STAND, Action.STAND, Action.STAND, Action.STAND,
         Action.HIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],
    12: [Action.HIT, Action.HIT, Action.STAND, Action.STAND, Action.STAND,
         Action.HIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],
    11: [Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.HIT],
    10: [Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT],
    9: [Action.HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
        Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT,
        Action.HIT, Action.HIT, Action.HIT],
    8: [Action.HIT] * 10,
    7: [Action.HIT] * 10,
    6: [Action.HIT] * 10,
    5: [Action.HIT] * 10,
    4: [Action.HIT] * 10,  # reachable only as unsplittable 2,2 after splitting
}


# Soft totals strategy
# Format: {total: [action for 2, 3, 4, 5, 6, 7, 8, 9, T, A]}
SOFT_TOTALS: Dict[int, list[Action]] = {
    21: [Action.STAND] * 10,  # A,10 (blackjack)
    20: [Action.STAND] * 10,  # A,9
    19: [Action.STAND] * 10,  # A,8
    18: [Action.STAND, Action.DOUBLE_OR_STAND, Action.DOUBLE_OR_STAND,
          Action.DOUBLE_OR_STAND, Action.DOUBLE_OR_STAND, Action.STAND,
          Action.STAND, Action.HIT, Action.HIT, Action.HIT],  # A,7
    17: [Action.HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT,
          Action.HIT, Action.HIT, Action.HIT],  # A,6
    16: [Action.HIT, Action.HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT, Action.HIT,
          Action.HIT, Action.HIT],  # A,5; S17 stagger: A,2-3 double 5-6; A,4-5 double 4-6.
    15: [Action.HIT, Action.HIT, Action.DOUBLE_OR_HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT, Action.HIT,
          Action.HIT, Action.HIT],  # A,4
    14: [Action.HIT, Action.HIT, Action.HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT, Action.HIT,
          Action.HIT, Action.HIT],  # A,3
    13: [Action.HIT, Action.HIT, Action.HIT, Action.DOUBLE_OR_HIT,
          Action.DOUBLE_OR_HIT, Action.HIT, Action.HIT, Action.HIT,
          Action.HIT, Action.HIT],  # A,2
    12: [Action.HIT] * 10,  # completeness row; A,A is classified as a pair
}


# Pairs strategy
# Format: {rank_value: [action for 2, 3, 4, 5, 6, 7, 8, 9, T, A]}
PAIRS: Dict[int, list[Action]] = {
    11: [Action.SPLIT] * 10,  # A,A
    10: [Action.STAND] * 10,  # T,T
    9: [Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT,
        Action.STAND, Action.SPLIT, Action.SPLIT, Action.STAND, Action.STAND],  # 9,9
    8: [Action.SPLIT] * 10,  # 8,8
    7: [Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT,
        Action.SPLIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],  # 7,7
    6: [Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT,
        Action.HIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],  # 6,6
    5: None,  # 5,5 treated as hard 10 (never split)
    4: [Action.HIT, Action.HIT, Action.HIT, Action.SPLIT, Action.SPLIT,
        Action.HIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],  # 4,4
    3: [Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT,
        Action.SPLIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],  # 3,3
    2: [Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT, Action.SPLIT,
        Action.SPLIT, Action.HIT, Action.HIT, Action.HIT, Action.HIT],  # 2,2
}


def get_upcard_index(upcard_rank: str) -> int:
    """
    Get the index for a dealer upcard rank.
    
    Args:
        upcard_rank: The dealer's upcard rank ('2'-'10', 'T', 'A')
        
    Returns:
        The index in the strategy arrays (0-9)
    """
    # Normalize '10' and face cards to 'T'
    if upcard_rank in ('10', 'J', 'Q', 'K'):
        upcard_rank = 'T'
    return UPCARD_ORDER.index(upcard_rank)


def lookup_strategy(hand_type: HandType, total: int, upcard_rank: str,
                    split_available: bool = True) -> Action:
    """
    Look up the correct basic strategy action.
    
    Args:
        hand_type: The type of hand (HARD, SOFT, or PAIR)
        total: For HARD/SOFT hands, the hand total. For PAIR hands, the card rank value
              (e.g., 5 for 5,5, 8 for 8,8, 11 for A,A). This convention allows the PAIRS
              table to use card values as keys without colliding with hand totals.
        upcard_rank: The dealer's upcard rank
        split_available: Whether a recommended pair split can be made; if false,
            pairs fall back to the hard-total row. A,A returns stand at the cap.
        
    Returns:
        The recommended action
    """
    upcard_idx = get_upcard_index(upcard_rank)
    
    if hand_type == HandType.PAIR:
        if total == 11 and not split_available:
            return Action.STAND
        if not split_available:
            hard_total = 10 if total == 5 else total * 2
            return HARD_TOTALS[hard_total][upcard_idx]
        # Special case: 5,5 treated as hard 10
        if total == 5:
            hand_type = HandType.HARD
            total = 10
        else:
            return PAIRS[total][upcard_idx]
    
    if hand_type == HandType.SOFT:
        return SOFT_TOTALS[total][upcard_idx]
    
    # Default to hard totals
    return HARD_TOTALS[total][upcard_idx]


def get_fallback_action(action: Action, can_double: bool, can_surrender: bool) -> Action:
    """
    Get the fallback action when the primary action is not available.
    
    Args:
        action: The recommended action from the strategy chart
        can_double: Whether doubling is allowed
        can_surrender: Whether surrendering is allowed
        
    Returns:
        The action to actually take
    """
    # Return the executable primary action, not a chart-cell marker. This makes
    # Ds execute through the same double branch as D when doubling is legal.
    if action == Action.DOUBLE:
        return Action.DOUBLE if can_double else Action.HIT
    if action == Action.DOUBLE_OR_STAND:
        return Action.DOUBLE if can_double else Action.STAND
    if action == Action.SURRENDER_OR_HIT and not can_surrender:
        return Action.HIT
    if action == Action.SURRENDER_OR_STAND:
        return Action.SURRENDER_OR_HIT if can_surrender else Action.STAND
    if action == Action.SURRENDER_OR_SPLIT:
        return Action.SURRENDER_OR_HIT if can_surrender else Action.SPLIT
    return action


def lookup_for_rules(hand_type: HandType, total: int, upcard_rank: str,
                     rules: RuleConfig, split_available: bool = True) -> Action:
    """Look up supported multi-deck total-dependent rule variants."""
    if rules.num_decks not in (4, 5, 6, 7, 8):
        raise ValueError("strategy supports 4–8 decks")
    if not rules.s17 and (rules.num_decks != 6 or not rules.das or not rules.surrender):
        raise ValueError("H17 strategy requires 6 decks, DAS and late surrender")
    idx = get_upcard_index(upcard_rank)
    up = UPCARD_ORDER[idx]
    if not rules.s17:
        if hand_type == HandType.HARD:
            if total == 11 and up == "A":
                return Action.DOUBLE
            if total == 15 and up == "A":
                return Action.SURRENDER_OR_HIT
            if total == 17 and up == "A":
                return Action.SURRENDER_OR_STAND
        if hand_type == HandType.SOFT and total == 18 and up == "2":
            return Action.DOUBLE_OR_STAND
        if hand_type == HandType.SOFT and total == 19 and up == "6":
            return Action.DOUBLE_OR_STAND
        if hand_type == HandType.PAIR and total == 8 and up == "A" and split_available:
            return Action.SURRENDER_OR_SPLIT
    if hand_type == HandType.PAIR and not rules.das and split_available:
        no_das_hits = {2: {"2", "3"}, 3: {"2", "3"},
                       4: set(UPCARD_ORDER), 6: {"2"}}
        if UPCARD_ORDER[idx] in no_das_hits.get(total, set()):
            return Action.HIT
    action = lookup_strategy(hand_type, total, upcard_rank, split_available)
    if action == Action.SURRENDER_OR_HIT and not rules.surrender:
        return Action.HIT
    return action


def is_action_correct(user_action: Action, chart_action: Action,
                      can_double: bool, can_surrender: bool) -> bool:
    """Compare a player's choice with the chart action after availability fallbacks."""
    expected = get_fallback_action(chart_action, can_double, can_surrender)
    return user_action == expected


def get_strategy_description(action: Action) -> str:
    """
    Get a human-readable description of an action.
    
    Args:
        action: The action to describe
        
    Returns:
        A string description of the action
    """
    descriptions = {
        Action.HIT: "Hit",
        Action.STAND: "Stand",
        Action.DOUBLE: "Double",
        Action.DOUBLE_OR_HIT: "Double",
        Action.DOUBLE_OR_STAND: "Double",
        Action.SPLIT: "Split",
        Action.SURRENDER_OR_HIT: "Surrender",
        Action.SURRENDER_OR_STAND: "Surrender",
        Action.SURRENDER_OR_SPLIT: "Surrender",
    }
    return descriptions[action]
