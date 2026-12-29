"""Exact finite-shoe EVs for initial non-pair decisions after a dealer peek.

This study tool optimizes hit/stand after a hit. It excludes splitting and
assumes no other exposed cards. Values are per original wager.
"""

from __future__ import annotations

import argparse
from functools import lru_cache

RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "T")
VALUES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)


def rank_index(rank: str) -> int:
    rank = rank.strip().upper()
    return RANKS.index("T" if rank in ("10", "J", "Q", "K") else rank)


def remove(counts: tuple[int, ...], i: int) -> tuple[int, ...]:
    return counts[:i] + (counts[i] - 1,) + counts[i + 1:]


def total(hard: int, ace: bool) -> int:
    return hard + 10 if ace and hard <= 11 else hard


def exact_evs(cards: list[str], upcard: str, *, decks: int = 6,
              s17: bool = True, surrender: bool = True) -> dict[str, float]:
    if len(cards) != 2 or decks < 1:
        raise ValueError("provide two cards and a positive deck count")
    player = [rank_index(c) for c in cards]
    if player[0] == player[1]:
        raise ValueError("pair decisions require a separate split analysis")
    up = rank_index(upcard)
    counts = [4 * decks] * 9 + [16 * decks]
    for i in [*player, up]:
        counts[i] -= 1
        if counts[i] < 0:
            raise ValueError("too many copies of a rank")
    if 0 in player and 9 in player:
        raise ValueError("natural blackjack has no decision")
    excluded = 9 if up == 0 else 0 if up == 9 else -1

    @lru_cache(maxsize=250_000)
    def dealer(c: tuple[int, ...], hard: int, ace: bool) -> tuple[float, ...]:
        value = total(hard, ace)
        if value >= 17 and not (value == 17 and ace and hard <= 7 and not s17):
            result = [0.0] * 6
            result[5 if value > 21 else value - 17] = 1.0
            return tuple(result)
        n = sum(c)
        if not n:
            raise ValueError("shoe exhausted during dealer play")
        result = [0.0] * 6
        for i, k in enumerate(c):
            if k:
                for j, p in enumerate(dealer(remove(c, i), hard + VALUES[i], ace or i == 0)):
                    result[j] += k / n * p
        return tuple(result)

    @lru_cache(maxsize=100_000)
    def stand(c: tuple[int, ...], value: int) -> float:
        eligible = sum(k for i, k in enumerate(c) if i != excluded)
        if not eligible:
            raise ValueError("no possible dealer hole card")
        ev = 0.0
        for i, k in enumerate(c):
            if k and i != excluded:
                dist = dealer(remove(c, i), VALUES[up] + VALUES[i], up == 0 or i == 0)
                ev += k / eligible * sum(
                    p * (1 if j == 5 or value > 17 + j else
                         0 if value == 17 + j else -1) for j, p in enumerate(dist))
        return ev

    def draw_probs(c: tuple[int, ...]):
        n = sum(c)
        eligible = sum(k for i, k in enumerate(c) if i != excluded)
        if n <= 1 or not eligible:
            raise ValueError("shoe exhausted during player play")
        for i, k in enumerate(c):
            if k:
                hole_probability = k / eligible if i != excluded else 0
                yield i, (k - hole_probability) / (n - 1)

    @lru_cache(maxsize=100_000)
    def best(c: tuple[int, ...], hard: int, ace: bool) -> float:
        value = total(hard, ace)
        if value > 21:
            return -1.0
        hold = stand(c, value)
        if value == 21:
            return hold
        return max(hold, hit(c, hard, ace))

    def hit(c: tuple[int, ...], hard: int, ace: bool) -> float:
        return sum(p * best(remove(c, i), hard + VALUES[i], ace or i == 0)
                   for i, p in draw_probs(c) if p)

    c = tuple(counts)
    hard = sum(VALUES[i] for i in player)
    ace = 0 in player
    try:
        result = {"H": hit(c, hard, ace), "S": stand(c, total(hard, ace)),
                  "D": 2 * sum(p * (-1 if total(hard + VALUES[i], ace or i == 0) > 21
                                    else stand(remove(c, i), total(hard + VALUES[i], ace or i == 0)))
                               for i, p in draw_probs(c) if p)}
        if surrender:
            result["R"] = -0.5
        return result
    finally:
        dealer.cache_clear()
        stand.cache_clear()
        best.cache_clear()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cards", help="two ranks, e.g. 8,7")
    parser.add_argument("upcard")
    parser.add_argument("--decks", type=int, default=6)
    parser.add_argument("--h17", action="store_true")
    parser.add_argument("--no-surrender", action="store_true")
    args = parser.parse_args()
    for action, ev in exact_evs(args.cards.split(","), args.upcard, decks=args.decks,
                                s17=not args.h17, surrender=not args.no_surrender).items():
        print(f"{action}: {ev:+.9f}")


if __name__ == "__main__":
    main()
