"""Finite-horizon blackjack bankroll experiments using the live game engine."""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field

from deviations import deviation_action, index_spot, insurance_recommended
from engine import Engine, Outcome
from hi_lo import HiLoCounter
from rules import RuleConfig
from strategy import Action


@dataclass(frozen=True)
class SimConfig:
    bankroll: float = 1000
    unit: float = 10
    table_max: float = 80
    rounds: int = 500
    trials: int = 100
    ramp: tuple[tuple[int, int], ...] = ((-100, 1), (1, 2), (2, 4), (3, 8))
    indices: bool = True
    rules: RuleConfig = field(default_factory=RuleConfig)

    def validate(self) -> None:
        if not all(math.isfinite(v) and v > 0 for v in
                   (self.bankroll, self.unit, self.table_max)):
            raise ValueError("bankroll, unit and table maximum must be finite and positive")
        if self.table_max < self.unit or self.bankroll < self.unit:
            raise ValueError("bankroll and table maximum must cover one unit")
        if self.rounds <= 0 or self.trials < 2:
            raise ValueError("rounds must be positive and trials at least two")
        if self.rules.num_decks not in (4, 5, 6, 7, 8):
            raise ValueError("simulation strategy supports 4–8 decks")
        if not self.rules.s17 and (self.rules.num_decks != 6 or not self.rules.das
                                   or not self.rules.surrender):
            raise ValueError("H17 requires 6 decks, DAS and surrender")
        if not 0.5 <= self.rules.penetration <= 0.85:
            raise ValueError("penetration must be between 0.5 and 0.85")
        if self.indices and (not self.rules.s17 or self.rules.num_decks != 6 or not self.rules.das
                             or not self.rules.surrender or not self.rules.resplit_aces
                             or self.rules.composition_dependent):
            raise ValueError("indices require 6 decks, S17, DAS, surrender and resplit aces")
        if self.rules.composition_dependent and self.rules.num_decks != 6:
            raise ValueError("composition exceptions require six decks")
        if (not self.ramp or
                any(units < 1 for _, units in self.ramp) or
                any(a[0] >= b[0] for a, b in zip(self.ramp, self.ramp[1:]))):
            raise ValueError("ramp needs ascending TC thresholds and positive units")


def parse_ramp(text: str) -> tuple[tuple[int, int], ...]:
    try:
        rows = tuple(tuple(map(int, entry.split(":"))) for entry in text.split(","))
        if any(len(row) != 2 for row in rows):
            raise ValueError
        return rows
    except ValueError as exc:
        raise ValueError("ramp format is -100:1,1:2,2:4,3:8") from exc


def bet_units(tc: int, ramp: tuple[tuple[int, int], ...]) -> int:
    return next((units for threshold, units in reversed(ramp) if tc >= threshold), ramp[0][1])


def _round(engine: Engine, counter: HiLoCounter, bet: float,
           bankroll: float, indices: bool) -> tuple[float, float]:
    """Return net profit and total amount staked, respecting available funds."""
    player, dealer, _ = engine.start_round()
    size = engine.config.num_decks * 52
    # Insurance is offered after the initial visible cards.
    if indices and dealer.cards[0].is_ace:
        insurance_tc = counter.tc_int(size - counter.cards_seen)
        insurance = bet / 2 if (insurance_recommended(insurance_tc)
                                 and bankroll >= 1.5 * bet) else 0.0
    else:
        insurance = 0.0
    insured_profit = 0.0
    dealer_bj = engine.dealer_peek(dealer)
    if insurance:
        insured_profit = 2 * insurance if dealer_bj else -insurance
    if player.is_blackjack():
        if not dealer_bj:
            engine.reveal_hole_card(dealer)
        return insured_profit + (0 if dealer_bj else 1.5 * bet), bet + insurance
    if dealer_bj:
        return insured_profit - bet, bet + insurance

    hands = [player]
    stakes = {id(player): bet}
    committed = bet + insurance
    splits = 0
    index = 0
    while index < len(hands):
        hand = hands[index]
        engine.prepare_split_hand(hand)
        while not hand.is_busted() and hand.value()[0] != 21:
            legal = engine.get_legal_actions(hand, splits)
            available = bankroll - committed
            if available + 1e-9 < stakes[id(hand)]:
                legal = [a for a in legal if a not in (Action.DOUBLE, Action.SPLIT)]
            if not legal:
                break
            action = engine.get_correct_action(hand, dealer.cards[0], legal)
            if indices:
                action = deviation_action(index_spot(hand, dealer.cards[0], legal),
                                          counter.tc_int(size - counter.cards_seen), action, legal)
            child, cont = engine.apply_action(hand, action, dealer.cards[0])
            if action == Action.DOUBLE:
                committed += stakes[id(hand)]
                stakes[id(hand)] *= 2
            if child is not None:
                committed += stakes[id(hand)]
                stakes[id(child)] = stakes[id(hand)]
                hands.insert(index + 1, child)
                splits += 1
            if not cont and not (hand.split_aces and hand.is_pair() and splits < 3):
                break
        index += 1
    if any(not h.is_busted() and not h.surrendered for h in hands):
        engine.play_dealer(dealer)
    else:
        engine.reveal_hole_card(dealer)
    profit = insured_profit
    for hand in hands:
        stake = stakes[id(hand)]
        outcome = engine.resolve_hand(hand, dealer)
        profit += (stake if outcome == Outcome.WIN else -stake if outcome == Outcome.LOSE
                   else -stake / 2 if outcome == Outcome.SURRENDER else 0)
    return profit, committed


def run_path(config: SimConfig, seed: int) -> dict[str, float]:
    config.validate()
    engine = Engine(config.rules, seed=seed)
    counter = HiLoCounter()
    engine.set_card_hook(counter.on_card_dealt)
    engine.set_card_revealed_hook(counter.on_card_revealed)
    engine.set_reshuffle_hook(counter.on_reshuffle)
    balance = peak = config.bankroll
    drawdown = wagered = 0.0
    played = 0
    for _ in range(config.rounds):
        if balance + 1e-9 < config.unit:
            break
        if engine.shoe.reshuffle_if_needed():
            engine.dealt_history.clear()
            counter.on_reshuffle()
        tc = counter.tc_int(config.rules.num_decks * 52 - counter.cards_seen)
        bet = min(config.unit * bet_units(tc, config.ramp), config.table_max,
                  math.floor((balance + 1e-9) / config.unit) * config.unit)
        profit, exposure = _round(engine, counter, bet, balance, config.indices)
        balance += profit
        wagered += exposure
        played += 1
        peak = max(peak, balance)
        drawdown = max(drawdown, peak - balance)
    return {"balance": balance, "profit": balance - config.bankroll, "rounds": played,
            "drawdown": drawdown, "staked": wagered,
            "ruined": float(balance + 1e-9 < config.unit)}


def run_experiment(config: SimConfig, seed: int = 0) -> dict[str, float]:
    config.validate()
    rng = random.Random(seed)
    paths = [run_path(config, rng.getrandbits(64)) for _ in range(config.trials)]
    profits = [p["profit"] for p in paths]
    ordered = sorted(profits)
    ruin = statistics.mean(p["ruined"] for p in paths)
    # Wilson interval for the observed finite-horizon ruin fraction.
    z = 1.96
    denominator = 1 + z * z / config.trials
    center = (ruin + z * z / (2 * config.trials)) / denominator
    radius = z * math.sqrt(ruin * (1 - ruin) / config.trials
                            + z * z / (4 * config.trials ** 2)) / denominator
    return {"mean_profit": statistics.mean(profits),
            "profit_se": statistics.stdev(profits) / math.sqrt(config.trials),
            "profit_p05": ordered[math.floor(0.05 * (len(ordered) - 1))],
            "profit_p50": statistics.median(profits),
            "profit_p95": ordered[math.ceil(0.95 * (len(ordered) - 1))],
            "mean_max_drawdown": statistics.mean(p["drawdown"] for p in paths),
            "ruin_fraction": ruin, "ruin_95_low": max(0.0, center - radius),
            "ruin_95_high": min(1.0, center + radius),
            "mean_rounds": statistics.mean(p["rounds"] for p in paths),
            "mean_staked": statistics.mean(p["staked"] for p in paths)}
