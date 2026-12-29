"""Hi-Lo index plays for 6D S17 DAS LS; indices use floor(TC)."""

from __future__ import annotations

from dataclasses import dataclass

from cards import Card
from hand import Hand
from stats_store import normalize_rank
from strategy import Action


@dataclass(frozen=True)
class Deviation:
    spot: str
    basic_action: Action | str
    deviated_action: Action | str
    index: int
    direction: str

    def active(self, tc_int: int) -> bool:
        if self.direction == "high":
            return tc_int >= self.index
        if self.direction == "below":
            return tc_int < self.index
        return tc_int <= self.index


# Illustrious 18 action indices for Hi-Lo under this project's rules.
# Keep values as data so live play, flashcards, and checks share one source.
DEVIATIONS = (
    Deviation("INSURANCE", "DECLINE", "INSURE", 3, "high"),
    Deviation("16 v T", Action.SURRENDER_OR_HIT, Action.STAND, 0, "high"),
    Deviation("15 v T", Action.SURRENDER_OR_HIT, Action.STAND, 4, "high"),
    Deviation("16 v 9", Action.SURRENDER_OR_HIT, Action.STAND, 5, "high"),
    Deviation("T,T v 5", Action.STAND, Action.SPLIT, 5, "high"),
    Deviation("T,T v 6", Action.STAND, Action.SPLIT, 4, "high"),
    Deviation("10 v T", Action.HIT, Action.DOUBLE, 4, "high"),
    Deviation("10 v A", Action.HIT, Action.DOUBLE, 4, "high"),
    Deviation("9 v 2", Action.HIT, Action.DOUBLE, 1, "high"),
    Deviation("9 v 7", Action.HIT, Action.DOUBLE, 3, "high"),
    Deviation("11 v A", Action.HIT, Action.DOUBLE, 1, "high"),
    Deviation("12 v 3", Action.HIT, Action.STAND, 2, "high"),
    Deviation("12 v 2", Action.HIT, Action.STAND, 3, "high"),
    Deviation("13 v 2", Action.STAND, Action.HIT, -1, "low"),
    Deviation("13 v 3", Action.STAND, Action.HIT, -2, "low"),
    Deviation("12 v 4", Action.STAND, Action.HIT, 0, "below"),
    Deviation("12 v 5", Action.STAND, Action.HIT, -2, "low"),
    Deviation("12 v 6", Action.STAND, Action.HIT, -1, "low"),
)
DEVIATIONS_BY_SPOT = {row.spot: row for row in DEVIATIONS}

# Late-surrender indices are evaluated before hit/stand indices when the
# original two-card hand may surrender.
SURRENDER_INDICES = {
    "14 v T": 3, "15 v T": 0, "15 v 9": 2, "15 v A": 1,
    "16 v T": -3,
}


def insurance_recommended(tc_int: int) -> bool:
    return DEVIATIONS_BY_SPOT["INSURANCE"].active(tc_int)


def index_spot(hand: Hand, upcard: Card, legal_actions: list[Action]) -> str:
    """Identify the decision being played, including pairs treated as totals."""
    total, soft = hand.value()
    dealer = normalize_rank(upcard.rank)
    if hand.is_pair() and hand.cards[0].value != 5 and Action.SPLIT in legal_actions:
        rank = normalize_rank(hand.cards[0].rank)
        return f"{rank},{rank} v {dealer}"
    if soft:
        return ""
    return f"{total} v {dealer}"


def deviation_action(spot: str, tc_int: int, basic_action: Action,
                     legal_actions: list[Action]) -> Action:
    """Return the active index action only when its availability permits it."""
    if spot in SURRENDER_INDICES and Action.SURRENDER_OR_HIT in legal_actions:
        return Action.SURRENDER_OR_HIT if tc_int >= SURRENDER_INDICES[spot] else Action.HIT
    if basic_action == Action.SURRENDER_OR_HIT:
        if Action.SURRENDER_OR_HIT in legal_actions:
            return basic_action
        basic_action = Action.HIT
    row = DEVIATIONS_BY_SPOT.get(spot)
    if row is None or row.spot == "INSURANCE" or not row.active(tc_int):
        return basic_action
    action = row.deviated_action
    if not isinstance(action, Action) or action not in legal_actions:
        return basic_action
    return action
