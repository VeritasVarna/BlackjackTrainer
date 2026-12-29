"""Strategy-table-derived flashcard drill mode."""

from __future__ import annotations

import random
import sys
import os
import time
from collections import Counter
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable

from cards import Card
from drill_stats import DrillStatsStore
from engine import Engine
from hand import Hand, HandType
from rules import RuleConfig
from stats_store import normalize_rank
from strategy import (
    Action, HARD_TOTALS, PAIRS, SOFT_TOTALS, UPCARD_ORDER,
    get_strategy_description, is_action_correct, lookup_strategy,
)
from trainer import Trainer
from deviations import DEVIATIONS, SURRENDER_INDICES, deviation_action, insurance_recommended
from mastery import review_bonus


DRILL_FILTERS = ("exceptions", "pairs", "soft", "doubles", "surrender", "all", "weak")
DRILL_MODES = (*DRILL_FILTERS, "hand", "deviations", "surrender-indices")
_EXCEPTION_ACTIONS = {Action.DOUBLE, Action.DOUBLE_OR_STAND,
                      Action.SPLIT, Action.SURRENDER_OR_HIT}
_ACTION_KEYS = {"H": Action.HIT, "S": Action.STAND, "D": Action.DOUBLE,
                "P": Action.SPLIT, "R": Action.SURRENDER_OR_HIT}
_SUITS = ("♠", "♥", "♦", "♣")
_TEN_RANKS = ("10", "J", "Q", "K")


@dataclass(frozen=True)
class DrillSpot:
    hand_type: HandType
    total: int
    upcard: str
    action: Action
    cards: tuple[str, str]
    label: str

    @property
    def key(self) -> tuple[str, int, str, str]:
        return (self.hand_type.value, self.total, self.upcard, self.action.value)

    def display(self, rng: random.Random) -> tuple[str, str, str]:
        shown = [f"{rank}{rng.choice(_SUITS)}" for rank in self.cards]
        upcard = f"{self.upcard}{rng.choice(_SUITS)}"
        return shown[0], shown[1], upcard


@dataclass
class DrillSummary:
    attempts: int
    correct: int
    spots: dict[str, dict[str, int]]

    @property
    def accuracy(self) -> float:
        return 100 * self.correct / self.attempts if self.attempts else 0.0


def _rank_label(pair_rank: int) -> str:
    return "A" if pair_rank == 11 else "T" if pair_rank == 10 else str(pair_rank)


def _hard_cards(total: int) -> tuple[str, str]:
    rank_values: list[tuple[str, int]] = [(str(v), v) for v in range(2, 10)]
    rank_values.extend((rank, 10) for rank in _TEN_RANKS)
    if total == 21:
        return "A", "K"
    candidates = [(a, b) for a, av in rank_values for b, bv in rank_values
                  if av + bv == total and a != b]
    return candidates[0]


def all_table_spots() -> list[DrillSpot]:
    """Enumerate table cells via the same lookup path used during play."""
    spots: list[DrillSpot] = []
    for total in sorted(total for total in HARD_TOTALS if total >= 5):
        cards = _hard_cards(total)
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.HARD, total, upcard)
            spots.append(DrillSpot(HandType.HARD, total, upcard, action, cards,
                                   f"{total} v {upcard}"))
    for total in sorted(total for total in SOFT_TOTALS if 13 <= total <= 20):
        soft_rank = str(total - 11)
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.SOFT, total, upcard)
            spots.append(DrillSpot(HandType.SOFT, total, upcard, action,
                                   ("A", soft_rank), f"A,{soft_rank} v {upcard}"))
    for pair_rank in PAIRS:
        label_rank = _rank_label(pair_rank)
        cards = (label_rank, label_rank)
        for upcard in UPCARD_ORDER:
            action = lookup_strategy(HandType.PAIR, pair_rank, upcard)
            spots.append(DrillSpot(HandType.PAIR, pair_rank, upcard, action, cards,
                                   f"{label_rank},{label_rank} v {upcard}"))
    return spots


def hard_naive_baseline(total: int, upcard: str) -> Action:
    """Simple hard-hand baseline used to find strategy exceptions."""
    dealer_value = 10 if upcard == "A" else (10 if upcard == "T" else int(upcard))
    if total >= 17 or (12 <= total <= 16 and 2 <= dealer_value <= 6):
        return Action.STAND
    return Action.HIT


def soft_naive_baseline(total: int) -> Action:
    """Simple soft-hand baseline: stand on 18+, hit below 18."""
    return Action.STAND if total >= 18 else Action.HIT


def pair_row_majority_action(pair_rank: int) -> Action:
    """Find the most common looked-up action in a pair row."""
    actions = [lookup_strategy(HandType.PAIR, pair_rank, upcard) for upcard in UPCARD_ORDER]
    return Counter(actions).most_common(1)[0][0]


def is_surprise_cell(spot: DrillSpot) -> bool:
    """Whether a cell differs from its simple baseline or its pair-row majority."""
    if spot.action in _EXCEPTION_ACTIONS:
        return True
    if spot.hand_type == HandType.HARD:
        return spot.action != hard_naive_baseline(spot.total, spot.upcard)
    if spot.hand_type == HandType.SOFT:
        return spot.action != soft_naive_baseline(spot.total)
    return spot.action != pair_row_majority_action(spot.total)


def _is_weak(spot: DrillSpot, store: DrillStatsStore | None) -> bool:
    if store is None:
        return False
    result = store.spot(spot.label)
    attempts = int(result.get("attempts", 0))
    correct = int(result.get("correct", 0))
    streak = int(result.get("streak", 0))
    below_target = attempts > 0 and correct / attempts < 0.9
    recent_miss = attempts > correct and streak < 5
    return below_target or recent_miss


def _matches_filter(spot: DrillSpot, filter_name: str,
                    store: DrillStatsStore | None = None) -> bool:
    if filter_name == "all":
        return True
    if filter_name == "exceptions":
        return is_surprise_cell(spot)
    if filter_name == "pairs":
        return spot.hand_type == HandType.PAIR
    if filter_name == "soft":
        return spot.hand_type == HandType.SOFT
    if filter_name == "doubles":
        return spot.action in {Action.DOUBLE, Action.DOUBLE_OR_STAND}
    if filter_name == "surrender":
        return spot.action == Action.SURRENDER_OR_HIT
    if filter_name == "weak":
        return _is_weak(spot, store)
    raise ValueError(f"Unknown drill filter: {filter_name}")


def generate_drill_deck(filter_name: str = "exceptions",
                        store: DrillStatsStore | None = None) -> list[DrillSpot]:
    """Build a deck directly from the strategy lookup tables."""
    if filter_name not in DRILL_FILTERS:
        raise ValueError(f"Unknown drill filter: {filter_name}")
    return [spot for spot in all_table_spots()
            if _matches_filter(spot, filter_name, store)]


def spot_weight(spot: DrillSpot, store: DrillStatsStore) -> int:
    """Return exception/base weight plus an unresolved-miss review bonus."""
    base = 3 if spot.action in _EXCEPTION_ACTIONS else 1
    result = store.spot(spot.label)
    if (int(result.get("attempts", 0)) > int(result.get("correct", 0))
            and int(result.get("streak", 0)) < 5):
        return base + 5
    return base + review_bonus(result)


def hand_mode_legal_actions(engine: Engine, hand: Hand) -> list[Action]:
    """Use the engine's authoritative availability rules for hand drills."""
    return engine.get_legal_actions(hand, split_count=0)


def _hand_spot_label(hand: Hand, upcard: Card) -> str:
    hand_type = hand.get_hand_type()
    total, _ = hand.value()
    dealer = normalize_rank(upcard.rank)
    if hand_type == HandType.PAIR:
        ranks = [normalize_rank(card.rank) for card in hand.cards]
        return f"{ranks[0]},{ranks[1]} v {dealer}"
    if hand_type == HandType.SOFT:
        if len(hand.cards) > 2:
            return f"s{total} v {dealer}"
        non_ace = next(card for card in hand.cards if not card.is_ace)
        return f"A,{normalize_rank(non_ace.rank)} v {dealer}"
    return f"{total} v {dealer}"


def _hand_action_key(action: Action) -> str:
    return "R" if action == Action.SURRENDER_OR_HIT else action.value


def _read_hand_key(legal_actions: list[Action],
                   input_fn: Callable[[str], str] | None) -> str:
    prompt = f"Action [{'/'.join(_hand_action_key(a) for a in legal_actions)}]: "
    if sys.stdin.isatty():
        print(prompt, end="", flush=True)
        key = Trainer._read_single_key()
        print(key)
        return key
    return (input_fn or input)(prompt).strip()


def _legal_key_hint(key: str, legal_actions: list[Action]) -> str:
    if key in {"D", "R"}:
        return f"{key} unavailable for this hand; choose {'/'.join(_hand_action_key(a) for a in legal_actions)}."
    return f"{key} unavailable now; choose {'/'.join(_hand_action_key(a) for a in legal_actions)}."


def run_hand_drill(*, store: DrillStatsStore | None = None,
                   rng: random.Random | None = None,
                   engine: Engine | None = None,
                   input_fn: Callable[[str], str] | None = None,
                   output: Callable[[str], None] = print,
                   no_color: bool = False, no_bell: bool = False) -> DrillSummary:
    """Play decision-only hands from a real shoe; never play or resolve the dealer."""
    store = store or DrillStatsStore()
    rng = rng or random.Random()
    engine = engine or Engine(RuleConfig(), rng=rng)
    output("Full-hand drill (decision-only; no dealer play or outcomes)")
    output("h/s/d/p/r • Q quit")
    attempts = correct_count = 0
    session_spots: dict[str, dict[str, int]] = defaultdict(lambda: {"attempts": 0, "correct": 0})

    def summary() -> DrillSummary:
        return DrillSummary(attempts, correct_count, dict(session_spots))

    try:
        while True:
            if engine.shoe.reshuffle_if_needed():
                engine.dealt_history.clear()
                output("\nShoe reshuffled.")
            hand = Hand([engine._deal_card(), engine._deal_card()])
            upcard = engine._deal_card()
            output(f"\nDealer upcard: {upcard}")
            output(f"Player: {', '.join(str(card) for card in hand.cards)}")
            if hand.is_blackjack():
                output("Blackjack — no decision.")
                continue

            while True:
                total, _ = hand.value()
                if hand.is_busted():
                    output("Busted — hand over.")
                    break
                if total == 21:
                    output("Auto-stand: 21 — hand over.")
                    break

                legal_actions = hand_mode_legal_actions(engine, hand)
                if not legal_actions:
                    output("Hand over.")
                    break
                correct_action = engine.get_correct_action(hand, upcard, legal_actions)
                started = time.monotonic()
                while True:
                    key = _read_hand_key(legal_actions, input_fn)
                    if key == "Q":
                        result = summary()
                        output(_summary_text(result))
                        return result
                    player_action = _ACTION_KEYS.get(key.upper())
                    if player_action not in legal_actions:
                        output(_legal_key_hint(key.upper(), legal_actions))
                        continue
                    break

                spot = _hand_spot_label(hand, upcard)
                is_correct = player_action == correct_action
                attempts += 1
                correct_count += int(is_correct)
                session_spots[spot]["attempts"] += 1
                session_spots[spot]["correct"] += int(is_correct)
                store.record(spot, is_correct, elapsed=time.monotonic() - started,
                             mode="hand")

                applied_action = player_action
                if is_correct:
                    output(_style("✓", "32", no_color))
                else:
                    applied_action = correct_action
                    if not no_bell:
                        output("\a")
                    output(_style("✗ MISS", "1;31", no_color))
                    output(_style(f"Correct play: {get_strategy_description(correct_action)}",
                                  "1;33", no_color))
                    output(f"Applying correct play: {get_strategy_description(correct_action)}")

                if applied_action == Action.SPLIT:
                    output("(split — hand over)")
                    break
                if applied_action == Action.SURRENDER_OR_HIT:
                    output("Surrender — hand over.")
                    break
                if applied_action == Action.STAND:
                    output("Stand — hand over.")
                    break

                old_card_count = len(hand.cards)
                engine.apply_action(hand, applied_action, upcard)
                if len(hand.cards) > old_card_count:
                    output(f"Drew: {hand.cards[-1]}")
                total, _ = hand.value()
                if hand.is_busted():
                    output("Busted — hand over.")
                    break
                if total == 21:
                    output("Auto-stand: 21 — hand over.")
                    break
                if applied_action == Action.DOUBLE:
                    output("Double — hand over.")
                    break
    except KeyboardInterrupt:
        result = summary()
        output(_summary_text(result))
        return result


def read_drill_key(input_fn: Callable[[str], str] | None = None) -> str:
    """Use the trainer's terminal-safe raw reader on TTYs and line input otherwise."""
    if sys.stdin.isatty():
        print("Action [H/S/D/P/R, Q]: ", end="", flush=True)
        key = Trainer._read_single_key()
        print(key)
        return key
    reader = input_fn or input
    return reader("Action [H/S/D/P/R, Q]: ").strip()


def _style(text: str, code: str, no_color: bool) -> str:
    if no_color or "NO_COLOR" in os.environ or not sys.stdout.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"


def _summary_text(summary: DrillSummary) -> str:
    lines = ["\nDrill session summary", f"Attempts: {summary.attempts}",
             f"Correct: {summary.correct}", f"Accuracy: {summary.accuracy:.1f}%",
             "Per-spot results (worst first):", "Spot             Correct  Attempts  Accuracy"]
    ordered = sorted(summary.spots.items(), key=lambda item: (
        item[1]["correct"] / item[1]["attempts"] if item[1]["attempts"] else 1,
        -(item[1]["attempts"] - item[1]["correct"]), -item[1]["attempts"], item[0]))
    for label, result in ordered:
        pct = 100 * result["correct"] / result["attempts"] if result["attempts"] else 0
        lines.append(f"{label:<16} {result['correct']:>7}  {result['attempts']:>8}  {pct:>7.1f}%")
    return "\n".join(lines)


def run_drill(filter_name: str = "exceptions", *,
              store: DrillStatsStore | None = None,
              rng: random.Random | None = None,
              input_fn: Callable[[str], str] | None = None,
              output: Callable[[str], None] = print,
              no_color: bool = False, no_bell: bool = False) -> DrillSummary:
    store = store or DrillStatsStore()
    deck = generate_drill_deck(filter_name, store)
    rng = rng or random.Random()
    if not deck:
        output(f"No spots match the {filter_name} drill filter yet.")
        summary = DrillSummary(0, 0, {})
        output(_summary_text(summary))
        return summary

    output(f"Flashcard drill: {filter_name} ({len(deck)} spots)")
    output("h/s/d/p/r • Q quit (totals hidden)")
    attempts = correct_count = 0
    session_spots: dict[str, dict[str, int]] = defaultdict(lambda: {"attempts": 0, "correct": 0})
    try:
        while True:
            weights = [spot_weight(candidate, store) for candidate in deck]
            spot = rng.choices(deck, weights=weights, k=1)[0]
            first, second, upcard = spot.display(rng)
            output(f"\nDealer upcard: {upcard}")
            output(f"Player: {first}, {second}")
            started = time.monotonic()
            while True:
                key = read_drill_key(input_fn)
                if key == "Q":
                    summary = DrillSummary(attempts, correct_count, dict(session_spots))
                    output(_summary_text(summary))
                    return summary
                action = _ACTION_KEYS.get(key.upper())
                if action is None:
                    output("Invalid key. Use h/s/d/p/r, or Q to quit.")
                    continue
                is_correct = is_action_correct(action, spot.action,
                                               can_double=True, can_surrender=True)
                attempts += 1
                correct_count += int(is_correct)
                session_spots[spot.label]["attempts"] += 1
                session_spots[spot.label]["correct"] += int(is_correct)
                store.record(spot.label, is_correct, elapsed=time.monotonic() - started)
                if is_correct:
                    output(_style("✓", "32", no_color))
                else:
                    if not no_bell:
                        output("\a")
                    output(_style("✗ MISS", "1;31", no_color))
                output(_style(f"Correct play: {get_strategy_description(spot.action)}",
                              "1;33", no_color))
                break
    except KeyboardInterrupt:
        summary = DrillSummary(attempts, correct_count, dict(session_spots))
        output(_summary_text(summary))
        return summary


def deviation_correct_action(spot: str, tc_int: int, surrender_available: bool = True) -> str:
    """Shared live/deck index evaluator, returning a display/key action."""
    row = next(row for row in DEVIATIONS if row.spot == spot)
    if row.spot == "INSURANCE":
        return "INSURE" if insurance_recommended(tc_int) else "DECLINE"
    basic = row.basic_action
    assert isinstance(basic, Action)
    legal = [Action.HIT, Action.STAND, Action.DOUBLE, Action.SPLIT]
    if surrender_available:
        legal.append(Action.SURRENDER_OR_HIT)
    selected = deviation_action(spot, tc_int, basic, legal)
    return "R" if selected == Action.SURRENDER_OR_HIT else selected.value


def deviation_drill_weight(spot: str, store: DrillStatsStore) -> int:
    result = store.spot(spot)
    return (8 if (result["attempts"] > result["correct"] and result["streak"] < 5)
            else 3 + review_bonus(result))


def run_deviation_drill(*, store: DrillStatsStore | None = None,
                        rng: random.Random | None = None,
                        input_fn: Callable[[str], str] | None = None,
                        output: Callable[[str], None] = print,
                        no_color: bool = False, no_bell: bool = False,
                        surrender_only: bool = False) -> DrillSummary:
    """Quiz the Hi-Lo index table, sharing per-spot weakness with other drills."""
    store = store or DrillStatsStore()
    rng = rng or random.Random()
    # Include three true counts on either side of each index to emphasize decisions
    # near the boundary, while the shared live evaluator determines the answer.
    from deviations import Deviation
    rows = ([Deviation(spot, Action.HIT, Action.SURRENDER_OR_HIT, index, "high")
             for spot, index in SURRENDER_INDICES.items()] if surrender_only else DEVIATIONS)
    cards = [(row, row.index + offset) for row in rows
             for offset in (-3, -2, -1, 0, 1, 2, 3)]
    labels = {row.spot: f"LS {row.spot}" if surrender_only else row.spot for row in rows}
    output("Hi-Lo deviation drill (TC uses floor convention)")
    output("h/s/d/p/r • Q quit")
    attempts = correct_count = 0
    session_spots: dict[str, dict[str, int]] = defaultdict(lambda: {"attempts": 0, "correct": 0})
    try:
        while True:
            weights = [deviation_drill_weight(row.spot, store) for row, _tc in cards]
            row, tc_int = rng.choices(cards, weights=weights, k=1)[0]
            expected = (("R" if tc_int >= row.index else "H") if surrender_only
                        else deviation_correct_action(row.spot, tc_int, surrender_available=False))
            output(f"\n{row.spot} at TC {tc_int:+d}")
            if surrender_only:
                output("Late surrender available.")
            elif row.spot in SURRENDER_INDICES or row.basic_action == Action.SURRENDER_OR_HIT:
                output("Late surrender unavailable.")
            started = time.monotonic()
            if row.spot == "INSURANCE":
                prompt = "Insurance [Y/N, Q]: "
                accepted = {"Y": "INSURE", "N": "DECLINE"}
            else:
                prompt = "Action [H/S/D/P/R, Q]: "
                accepted = {key: key for key in "HSDPR"}
            while True:
                if sys.stdin.isatty():
                    print(prompt, end="", flush=True)
                    raw = Trainer._read_single_key()
                    print(raw)
                else:
                    raw = (input_fn or input)(prompt)
                key = raw.strip().upper()
                if key == "Q":
                    summary = DrillSummary(attempts, correct_count, dict(session_spots))
                    output(_summary_text(summary))
                    return summary
                answer = accepted.get(key)
                if answer is None:
                    output("Invalid key. Try again, or Q to quit.")
                    continue
                is_correct = answer == expected
                attempts += 1
                correct_count += int(is_correct)
                label = labels[row.spot]
                session_spots[label]["attempts"] += 1
                session_spots[label]["correct"] += int(is_correct)
                store.record(label, is_correct, elapsed=time.monotonic() - started,
                             mode="deviation")
                output(_style("✓" if is_correct else "✗ MISS",
                              "32" if is_correct else "1;31", no_color))
                if not is_correct and not no_bell:
                    output("\a")
                output(f"Correct play: {'Insure' if expected == 'INSURE' else 'Decline' if expected == 'DECLINE' else expected}")
                break
    except KeyboardInterrupt:
        summary = DrillSummary(attempts, correct_count, dict(session_spots))
        output(_summary_text(summary))
        return summary
