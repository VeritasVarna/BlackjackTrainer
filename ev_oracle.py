"""Monte Carlo EV comparison for a specified first blackjack action."""

from __future__ import annotations

import argparse
import copy
import functools
import math
import random
from collections import Counter
from dataclasses import dataclass

from cards import Card
from engine import Engine, Outcome
from hand import Hand
from hi_lo import HI_LO_VALUES
from rules import RuleConfig
from strategy import Action, get_fallback_action, lookup_strategy


RANK_ALIASES = {**{str(value): str(value) for value in range(2, 10)},
                "10": "10", "T": "10", "J": "J", "Q": "Q", "K": "K", "A": "A"}
ACTION_ALIASES = {"H": Action.HIT, "S": Action.STAND, "D": Action.DOUBLE,
                  "DS": Action.DOUBLE_OR_STAND, "P": Action.SPLIT,
                  "R": Action.SURRENDER_OR_HIT}


def _validate_request(player_ranks: list[str], actions: list[Action],
                      n_trials: int) -> None:
    """Reject impossible requests before entering a sampling loop."""
    if len(player_ranks) != 2:
        raise ValueError("player_cards must specify exactly two ranks")
    if n_trials < 2:
        raise ValueError("n_trials must be at least 2")
    if not actions or len(set(actions)) != len(actions):
        raise ValueError("provide one or more distinct actions")
    player = Hand([Card(rank, "♠") for rank in player_ranks])
    if player.is_blackjack():
        raise ValueError("a natural blackjack has no player decision")
    engine = Engine(RuleConfig(), seed=0)
    legal = engine.get_legal_actions(player, 0)
    for action in actions:
        executable = get_fallback_action(action, Action.DOUBLE in legal,
                                         Action.SURRENDER_OR_HIT in legal)
        if executable not in legal:
            raise ValueError(f"action {action.value} is unavailable for this hand")


@dataclass(frozen=True)
class Estimate:
    mean: float
    standard_error: float
    trials: int


def _rank(card_rank: str) -> str:
    upper = card_rank.upper()
    if upper not in RANK_ALIASES:
        raise ValueError(f"invalid card rank: {card_rank}")
    return RANK_ALIASES[upper]


class WeightedShoe:
    """Uniform shuffled-shoe draws represented as weighted draws without replacement."""

    def __init__(self, rng: random.Random, player_ranks: list[str], upcard_rank: str) -> None:
        self.rng = rng
        self.counts = {rank: 24 for rank in DeckRanks}
        for rank in player_ranks + [upcard_rank]:
            if self.counts[rank] <= 0:
                raise ValueError(f"too many forced copies of {rank}")
            self.counts[rank] -= 1
        self.dealt_cards: list[Card] = []

    def deal(self) -> Card:
        total = sum(self.counts.values())
        if total <= 0:
            raise ValueError("Shoe is empty")
        pick = self.rng.randrange(total)
        for rank, count in self.counts.items():
            if pick < count:
                self.counts[rank] -= 1
                card = Card(rank, self.rng.choice(CardSuits))
                self.dealt_cards.append(card)
                return card
            pick -= count
        raise AssertionError("weighted shoe selection failed")


DeckRanks = tuple("2 3 4 5 6 7 8 9 10 J Q K A".split())
CardSuits = ("♠", "♥", "♦", "♣")
BASE_CARDS = tuple(Card(rank, suit) for _deck in range(6)
                   for suit in CardSuits for rank in DeckRanks)
BURN_GROUPS = {
    1: tuple(card for card in BASE_CARDS if HI_LO_VALUES[card.rank] == 1),
    0: tuple(card for card in BASE_CARDS if HI_LO_VALUES[card.rank] == 0),
    -1: tuple(card for card in BASE_CARDS if HI_LO_VALUES[card.rank] == -1),
}


@dataclass(frozen=True)
class ConditionedEstimate:
    estimates: dict[str, Estimate]
    paired_differences: dict[tuple[str, str], tuple[float, float]]
    actual_tc_mean: float
    actual_tc_int_min: int
    actual_tc_int_max: int
    trials: int


class CardListShoe:
    """Pre-shuffled finite unseen shoe used by the conditioned oracle."""

    def __init__(self, cards: list[Card]) -> None:
        self.cards = cards

    def deal(self) -> Card:
        return self.cards.pop()


@functools.lru_cache(maxsize=128)
def _burn_compositions(size: int, rc: int) -> tuple[tuple[int, int, int, int], ...]:
    """Possible low/neutral/high card counts for an exact-RC burn pile."""
    low_total, neutral_total, high_total = 120, 72, 120
    choices = []
    for low in range(max(0, rc), min(size, low_total) + 1):
        high = low - rc
        neutral = size - low - high
        if (0 <= high <= high_total and 0 <= neutral <= neutral_total):
            weight = (math.comb(low_total, low) * math.comb(neutral_total, neutral)
                      * math.comb(high_total, high))
            if weight:
                choices.append((low, neutral, high, weight))
    return tuple(choices)


def _sample_burn_pile(size: int, rc: int, rng: random.Random) -> list[Card] | None:
    """Sample a burn pile conditional on its exact Hi-Lo RC."""
    choices = _burn_compositions(size, rc)
    if not choices:
        return None
    total_weight = sum(choice[3] for choice in choices)
    pick = rng.randrange(total_weight)
    selected = choices[-1]
    for choice in choices:
        if pick < choice[3]:
            selected = choice
            break
        pick -= choice[3]

    low, neutral, high, _weight = selected
    burned = (rng.sample(BURN_GROUPS[1], low) + rng.sample(BURN_GROUPS[0], neutral)
              + rng.sample(BURN_GROUPS[-1], high))
    assert len(burned) == size
    by_rank = Counter(card.rank for card in burned)
    assert all(count <= 24 for count in by_rank.values())
    assert sum(card.is_ten for card in burned) <= 96
    assert sum(HI_LO_VALUES[card.rank] for card in burned) == rc
    return burned


def _burn_parameters(player_ranks: list[str], upcard_rank: str,
                     target_tc: float) -> tuple[int, int]:
    visible_rc = sum(HI_LO_VALUES[rank] for rank in player_ranks + [upcard_rank])
    for burn_size in range(24, 120):
        remaining_for_count = 312 - burn_size - len(player_ranks) - 1
        burn_rc = round(target_tc * remaining_for_count / 52) - visible_rc
        if _burn_compositions(burn_size, burn_rc):
            return burn_size, burn_rc
    raise ValueError(f"cannot condition a six-deck shoe at TC {target_tc}")


def _conditioned_trial(player_ranks: list[str], upcard_rank: str, target_tc: float,
                       burn_size: int, burn_rc: int, rng: random.Random,
                       *, insurance: bool = False
                       ) -> tuple[Engine, Hand, Hand, float, int] | None:
    """Construct a trial from a standard shoe and an RC-conditioned burn pile."""
    burn = _sample_burn_pile(burn_size, burn_rc, rng)
    if burn is None:
        return None
    burned_ids = {id(card) for card in burn}
    unseen = [card for card in BASE_CARDS if id(card) not in burned_ids]

    def take_rank(rank: str) -> Card | None:
        indexes = [i for i, card in enumerate(unseen) if card.rank == rank]
        if not indexes:
            return None
        return unseen.pop(rng.choice(indexes))

    player_cards = []
    for rank in player_ranks:
        card = take_rank(rank)
        if card is None:
            return None
        player_cards.append(card)
    upcard = take_rank(upcard_rank)
    if upcard is None or not unseen:
        return None
    hole = unseen.pop(rng.randrange(len(unseen)))
    rng.shuffle(unseen)
    denominator = (312 - burn_size - len(player_ranks) - 1) / 52
    actual_rc = burn_rc + sum(HI_LO_VALUES[card.rank] for card in player_cards + [upcard])
    actual_tc = actual_rc / denominator
    if abs(actual_tc - target_tc) > 0.5:
        return None

    config = RuleConfig(num_decks=6, s17=True, das=True, surrender=True,
                        resplit_aces=True)
    engine = Engine.__new__(Engine)
    engine.config = config
    engine.rng = rng
    engine.shoe = CardListShoe(unseen)
    engine.card_hook = None
    engine.card_revealed_hook = None
    engine.reshuffle_hook = None
    engine.dealt_history = []
    engine._revealed_hole_hand_ids = set()
    engine._dealing_hidden_card = False
    player = Hand(cards=player_cards)
    dealer = Hand(cards=[upcard, hole])
    if not insurance and engine.dealer_peek(dealer):
        return None
    return engine, player, dealer, actual_tc, math.floor(actual_tc)


def _conditioned_profit(engine: Engine, player: Hand, dealer: Hand,
                        first_action: Action) -> float | None:
    """Apply an action, continue with basic strategy, and return unit profit."""
    legal = engine.get_legal_actions(player, 0)
    first_action = get_fallback_action(first_action, Action.DOUBLE in legal,
                                       Action.SURRENDER_OR_HIT in legal)
    if first_action not in legal:
        return None
    first_stake = 2.0 if first_action == Action.DOUBLE else 1.0
    child, should_continue = engine.apply_action(player, first_action, dealer.cards[0])
    hands = [player]
    stakes = {id(player): first_stake}
    if child is not None:
        hands.append(child)
        stakes[id(child)] = 1.0
    if first_action == Action.SPLIT:
        split_count = 1
        index = 0
        while index < len(hands):
            hand = hands[index]
            engine.prepare_split_hand(hand)
            while not hand.is_busted() and not hand.surrendered:
                choices = engine.get_legal_actions(hand, split_count)
                if not choices:
                    break
                action = engine.get_correct_action(hand, dealer.cards[0], choices)
                next_hand, cont = engine.apply_action(hand, action, dealer.cards[0])
                if action == Action.DOUBLE:
                    stakes[id(hand)] *= 2
                if action == Action.SPLIT and next_hand is not None:
                    stakes[id(next_hand)] = 1.0
                    hands.insert(index + 1, next_hand)
                    split_count += 1
                if not cont:
                    can_resplit_aces = (hand.split_aces and hand.is_pair()
                                        and split_count < 3)
                    if not can_resplit_aces:
                        break
            index += 1
    elif should_continue:
        while not player.is_busted() and not player.surrendered:
            choices = engine.get_legal_actions(player, 0)
            if not choices:
                break
            action = engine.get_correct_action(player, dealer.cards[0], choices)
            _, cont = engine.apply_action(player, action, dealer.cards[0])
            if action == Action.DOUBLE:
                stakes[id(player)] *= 2
            if not cont:
                break

    if any(not hand.is_busted() and not hand.surrendered for hand in hands):
        engine.play_dealer(dealer)
    profit = 0.0
    for hand in hands:
        if hand.surrendered:
            profit -= 0.5 * stakes[id(hand)]
        else:
            result = engine.resolve_hand(hand, dealer)
            profit += stakes[id(hand)] if result == Outcome.WIN else (
                -stakes[id(hand)] if result == Outcome.LOSE else 0.0)
    return profit


def _clone_conditioned_state(template: Engine, player: Hand,
                             dealer: Hand) -> tuple[Engine, Hand, Hand]:
    cloned = Engine.__new__(Engine)
    cloned.config = template.config
    cloned.rng = template.rng
    cloned.shoe = CardListShoe(list(template.shoe.cards))
    cloned.card_hook = None
    cloned.card_revealed_hook = None
    cloned.reshuffle_hook = None
    cloned.dealt_history = list(template.dealt_history)
    cloned._revealed_hole_hand_ids = set()
    cloned._dealing_hidden_card = False
    player_copy, dealer_copy = copy.deepcopy((player, dealer))
    return cloned, player_copy, dealer_copy


def compare_conditioned_actions(player_cards: list[str] | str, upcard_rank: str,
                                actions: list[Action], target_tc: float,
                                n_trials: int, rng: random.Random
                                ) -> ConditionedEstimate:
    """Paired action EVs at actual TC, using identical conditioned shoe copies."""
    if isinstance(player_cards, str):
        player_cards = [part.strip() for part in player_cards.split(",")]
    player_ranks = [_rank(rank) for rank in player_cards]
    upcard_rank = _rank(upcard_rank)
    _validate_request(player_ranks, actions, n_trials)
    if not math.isfinite(target_tc):
        raise ValueError("target_tc must be finite")
    burn_size, burn_rc = _burn_parameters(player_ranks, upcard_rank, target_tc)
    sums = {action.value: [] for action in actions}
    actual_tcs: list[float] = []
    integer_tcs: list[int] = []
    while len(actual_tcs) < n_trials:
        trial = _conditioned_trial(player_ranks, upcard_rank, target_tc,
                                   burn_size, burn_rc, rng)
        if trial is None:
            continue
        template, player, dealer, actual_tc, tc_int = trial
        profits: dict[str, float] = {}
        for action in actions:
            cloned_engine, cloned_player, cloned_dealer = _clone_conditioned_state(
                template, player, dealer)
            profit = _conditioned_profit(cloned_engine, cloned_player,
                                         cloned_dealer, action)
            if profit is None:
                break
            profits[action.value] = profit
        if len(profits) != len(actions):
            continue
        for action in actions:
            sums[action.value].append(profits[action.value])
        actual_tcs.append(actual_tc)
        integer_tcs.append(tc_int)

    estimates: dict[str, Estimate] = {}
    for action in actions:
        values = sums[action.value]
        mean = sum(values) / n_trials
        variance = sum((value - mean) ** 2 for value in values) / max(1, n_trials - 1)
        estimates[action.value] = Estimate(mean, math.sqrt(variance / n_trials), n_trials)
    paired: dict[tuple[str, str], tuple[float, float]] = {}
    for i, first in enumerate(actions):
        for second in actions[i + 1:]:
            differences = [a - b for a, b in zip(sums[first.value], sums[second.value])]
            mean = sum(differences) / n_trials
            variance = sum((value - mean) ** 2 for value in differences) / max(1, n_trials - 1)
            paired[(first.value, second.value)] = (mean, math.sqrt(variance / n_trials))
    return ConditionedEstimate(estimates, paired, sum(actual_tcs) / n_trials,
                               min(integer_tcs), max(integer_tcs), n_trials)


def estimate_conditioned_insurance(player_cards: list[str] | str, target_tc: float,
                                   n_trials: int, rng: random.Random) -> Estimate:
    """Insurance half-unit EV for an ace upcard under the conditioned count."""
    if isinstance(player_cards, str):
        player_cards = [part.strip() for part in player_cards.split(",")]
    player_ranks = [_rank(rank) for rank in player_cards]
    if len(player_ranks) != 2 or n_trials < 2 or not math.isfinite(target_tc):
        raise ValueError("provide two player cards, at least two trials and a finite TC")
    burn_size, burn_rc = _burn_parameters(player_ranks, "A", target_tc)
    profits = []
    while len(profits) < n_trials:
        trial = _conditioned_trial(player_ranks, "A", target_tc,
                                   burn_size, burn_rc, rng, insurance=True)
        if trial is None:
            continue
        _engine, _player, dealer, _actual_tc, _tc_int = trial
        profits.append(1.0 if dealer.cards[1].is_ten else -0.5)
    mean = sum(profits) / n_trials
    variance = sum((value - mean) ** 2 for value in profits) / max(1, n_trials - 1)
    return Estimate(mean, math.sqrt(variance / n_trials), n_trials)


def _new_engine(rng: random.Random, player_ranks: list[str], upcard_rank: str) -> Engine:
    config = RuleConfig(num_decks=6, s17=True, das=True, surrender=True, resplit_aces=True)
    engine = Engine.__new__(Engine)
    engine.config = config
    engine.rng = rng
    engine.shoe = WeightedShoe(rng, player_ranks, upcard_rank)
    engine.card_hook = None
    engine.reshuffle_hook = None
    engine.dealt_history = []
    return engine


def _deal_forced(engine: Engine, player_ranks: list[str], upcard_rank: str) -> tuple[Hand, Hand]:
    # Forced cards have already been removed from the finite shoe inventory.
    player_cards = [Card(rank, engine.rng.choice(CardSuits)) for rank in player_ranks]
    upcard = Card(upcard_rank, engine.rng.choice(CardSuits))
    dealer_hole = engine._deal_card()
    player = Hand(cards=player_cards)
    dealer = Hand(cards=[upcard, dealer_hole])
    return player, dealer


def ev_for_cell(player_cards: list[str] | str, upcard_rank: str, action: Action,
                n_trials: int, rng: random.Random) -> Estimate:
    """Estimate first-action EV with fresh shuffled 6-deck shoes and dealer peek conditioning."""
    if isinstance(player_cards, str):
        player_cards = [part.strip() for part in player_cards.split(",")]
    player_ranks = [_rank(rank) for rank in player_cards]
    upcard_rank = _rank(upcard_rank)
    _validate_request(player_ranks, [action], n_trials)

    profits: list[float] = []
    while len(profits) < n_trials:
        engine = _new_engine(rng, player_ranks, upcard_rank)
        player, dealer = _deal_forced(engine, player_ranks, upcard_rank)
        if engine.dealer_peek(dealer):
            continue
        legal = engine.get_legal_actions(player, 0)
        chart_action = lookup_strategy(player.get_hand_type(), player.get_strategy_total(),
                                       dealer.cards[0].rank,
                                       split_available=Action.SPLIT in legal)
        first_action = get_fallback_action(chart_action, Action.DOUBLE in legal,
                                           Action.SURRENDER_OR_HIT in legal)
        if action == Action.DOUBLE_OR_STAND:
            first_action = get_fallback_action(Action.DOUBLE_OR_STAND,
                                               Action.DOUBLE in legal, False)
        elif action == Action.SURRENDER_OR_HIT:
            first_action = get_fallback_action(action, Action.DOUBLE in legal,
                                               Action.SURRENDER_OR_HIT in legal)
        else:
            first_action = action
        if first_action not in legal:
            # Explicit choices are first actions; reject unavailable ones.
            continue
        new_hand, should_continue = engine.apply_action(player, first_action, dealer.cards[0])
        hands = [player]
        if new_hand is not None:
            hands.append(new_hand)
        stakes = {id(hand): 1.0 for hand in hands}
        if first_action == Action.DOUBLE:
            stakes[id(player)] = 2.0
        if first_action == Action.SPLIT:
            split_count = 1
            hand_index = 0
            while hand_index < len(hands):
                hand = hands[hand_index]
                engine.prepare_split_hand(hand)
                while not hand.is_busted() and not hand.surrendered:
                    legal_next = engine.get_legal_actions(hand, split_count)
                    if not legal_next:
                        break
                    next_action = engine.get_correct_action(hand, dealer.cards[0], legal_next)
                    child, cont = engine.apply_action(hand, next_action, dealer.cards[0])
                    if next_action == Action.DOUBLE:
                        stakes[id(hand)] *= 2
                    if next_action == Action.SPLIT and child is not None:
                        stakes[id(child)] = 1.0
                        hands.insert(hand_index + 1, child)
                        split_count += 1
                    if not cont:
                        can_resplit = hand.split_aces and hand.is_pair() and split_count < 3
                        if not can_resplit:
                            break
                hand_index += 1
            active = [hand for hand in hands if not hand.is_busted() and not hand.surrendered]
            if active:
                engine.play_dealer(dealer)
            profit = sum(
                -0.5 * stakes[id(hand)] if hand.surrendered else
                stakes[id(hand)] if engine.resolve_hand(hand, dealer) == Outcome.WIN else
                -stakes[id(hand)] if engine.resolve_hand(hand, dealer) == Outcome.LOSE else 0.0
                for hand in hands
            )
        else:
            if should_continue:
                # Continue the same hand under strategy, retaining doubled stake if any.
                if first_action == Action.DOUBLE:
                    # Double always ends the player's turn.
                    pass
                else:
                    while not player.is_busted() and not player.surrendered:
                        legal_next = engine.get_legal_actions(player, 0)
                        if not legal_next:
                            break
                        next_action = engine.get_correct_action(player, dealer.cards[0], legal_next)
                        _, cont = engine.apply_action(player, next_action, dealer.cards[0])
                        if next_action == Action.DOUBLE:
                            stakes[id(player)] *= 2
                        if not cont:
                            break
            if not player.is_busted() and not player.surrendered:
                engine.play_dealer(dealer)
            if player.surrendered:
                profit = -0.5 * stakes[id(player)]
            else:
                outcome = engine.resolve_hand(player, dealer)
                profit = stakes[id(player)] if outcome == Outcome.WIN else -stakes[id(player)] if outcome == Outcome.LOSE else 0.0
        profits.append(profit)

    mean = sum(profits) / n_trials
    variance = sum((profit - mean) ** 2 for profit in profits) / (n_trials - 1)
    return Estimate(mean, math.sqrt(variance / n_trials), n_trials)


def _compare(estimates: list[tuple[str, Estimate]]) -> str:
    if len(estimates) != 2:
        return ""
    (name_a, a), (name_b, b) = estimates
    margin = a.mean - b.mean
    threshold = 2 * math.sqrt(a.standard_error ** 2 + b.standard_error ** 2)
    if abs(margin) <= threshold:
        verdict = "indistinguishable within 2 combined SE"
    else:
        winner = name_a if margin > 0 else name_b
        verdict = f"{winner} better"
    return f"Margin {name_a}-{name_b}: {margin:+.6f}; {verdict}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player_cards", help="two ranks, e.g. A,5 or 10,10")
    parser.add_argument("upcard_rank")
    parser.add_argument("--actions", nargs="+",
                        help="actions to compare: H S D Ds P R")
    parser.add_argument("-n", "--trials", type=int, default=2_000_000)
    parser.add_argument("--seed", type=int, default=20260927)
    parser.add_argument("--target-tc", type=float,
                        help="condition a trial shoe on this actual decision-point TC")
    parser.add_argument("--insurance", action="store_true",
                        help="estimate half-unit insurance EV (dealer upcard is A)")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    if args.target_tc is not None:
        if args.insurance:
            estimate = estimate_conditioned_insurance(
                args.player_cards, args.target_tc, args.trials, rng)
            print(f"Insurance: EV {estimate.mean:+.6f} ± {estimate.standard_error:.6f} SE "
                  f"(n={estimate.trials}, target TC={args.target_tc:+.1f})")
            return
        if not args.actions:
            parser.error("--actions is required unless --insurance is used")
        actions = []
        for code in args.actions:
            try:
                actions.append(ACTION_ALIASES[code.upper()])
            except KeyError as exc:
                parser.error(f"unknown action {code!r}")
                raise exc
        result = compare_conditioned_actions(args.player_cards, args.upcard_rank,
                                             actions, args.target_tc, args.trials, rng)
        print(f"Actual TC: {result.actual_tc_mean:+.3f}; TC_int range: "
              f"{result.actual_tc_int_min}..{result.actual_tc_int_max}; "
              f"trials={result.trials}")
        for action, estimate in result.estimates.items():
            print(f"{action}: EV {estimate.mean:+.6f} ± {estimate.standard_error:.6f} SE")
        for (first, second), (margin, se) in result.paired_differences.items():
            print(f"Margin {first}-{second}: {margin:+.6f} ± {2 * se:.6f} "
                  f"(2 paired SE)")
        return
    if not args.actions:
        parser.error("--actions is required")
    estimates = []
    for code in args.actions:
        try:
            action = ACTION_ALIASES[code.upper()]
        except KeyError as exc:
            parser.error(f"unknown action {code!r}")
            raise exc
        estimate = ev_for_cell(args.player_cards, args.upcard_rank, action, args.trials, rng)
        print(f"{code.upper()}: EV {estimate.mean:+.6f} ± {estimate.standard_error:.6f} SE "
              f"(n={estimate.trials})")
        estimates.append((code.upper(), estimate))
    if len(estimates) == 2:
        print(_compare(estimates))


if __name__ == "__main__":
    main()
