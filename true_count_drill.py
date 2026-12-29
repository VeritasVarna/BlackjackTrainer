"""Discard-tray and true-count estimation practice."""

from __future__ import annotations

import random
import math
import time
from dataclasses import dataclass
from typing import Callable

from cards import Deck
from hi_lo import HI_LO_VALUES
from drill_stats import DrillStatsStore


@dataclass(frozen=True)
class CountQuestion:
    decks: int
    discarded: int
    running_count: int

    @property
    def remaining(self) -> float:
        return self.decks - self.discarded / 52

    @property
    def true_count(self) -> float:
        return self.running_count / self.remaining


def make_question(rng: random.Random, decks: int = 6) -> CountQuestion:
    if decks < 2:
        raise ValueError("at least two decks are required")
    # Quarter-deck increments keep the visual and the answer consistent.
    discarded = rng.randint(2, decks * 4 - 2) * 13
    cards = Deck().cards * decks
    rng.shuffle(cards)
    return CountQuestion(decks, discarded,
                         sum(HI_LO_VALUES[c.rank] for c in cards[:discarded]))


def render_tray(question: CountQuestion) -> str:
    """Each filled segment represents a quarter deck in the discard tray."""
    quarters = question.discarded // 13
    stacks = ["".join("■" if i * 4 + j < quarters else "·"
                      for j in range(4)) for i in range(question.decks)]
    return "Discard tray (each square = ¼ deck)\n" + "  ".join(stacks)


def grade_question(question: CountQuestion, decks: float, tc: int) -> tuple[bool, bool]:
    return abs(decks - question.remaining) <= 0.125, tc == math.floor(question.true_count)


def run_true_count_drill(*, rng: random.Random | None = None, decks: int = 6,
                         store: DrillStatsStore | None = None,
                         input_fn: Callable[[str], str] = input,
                         output: Callable[[str], None] = print) -> tuple[int, int, int]:
    rng = rng or random.Random()
    store = store or DrillStatsStore()
    attempts = deck_correct = tc_correct = 0
    output("True-count estimation · enter Q to quit")
    while True:
        question = make_question(rng, decks)
        output(render_tray(question))
        output(f"Running count: {question.running_count:+d}")
        started = time.monotonic()
        raw = input_fn("Decks remaining: ").strip()
        if raw.upper() == "Q":
            break
        try:
            estimate = float(raw)
        except ValueError:
            output("Enter a number of decks.")
            continue
        raw = input_fn("True count (floor): ").strip()
        if raw.upper() == "Q":
            break
        try:
            tc = int(raw)
        except ValueError:
            output("Enter an integer true count.")
            continue
        d_ok, t_ok = grade_question(question, estimate, tc)
        attempts += 1
        deck_correct += d_ok
        tc_correct += t_ok
        store.record("Deck estimation", d_ok, mode="true-count")
        store.record("TC calculation", t_ok, mode="true-count",
                     elapsed=time.monotonic() - started)
        output(f"{'✓' if d_ok else '✗'} Decks {question.remaining:.2f}; "
               f"{'✓' if t_ok else '✗'} TC {question.true_count:+.2f} "
               f"(floor {math.floor(question.true_count):+d})")
    output(f"Attempts {attempts}; decks correct {deck_correct}; TC correct {tc_correct}")
    return attempts, deck_correct, tc_correct
