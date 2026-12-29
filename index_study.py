"""Estimate index-boundary EV margins with conditioned finite-shoe trials."""

import argparse
import random

from deviations import DEVIATIONS, DEVIATIONS_BY_SPOT, SURRENDER_INDICES
from ev_oracle import compare_conditioned_actions, estimate_conditioned_insurance
from strategy import Action


def study(spot: str, trials: int, seed: int) -> list[str]:
    if spot not in DEVIATIONS_BY_SPOT or trials < 2:
        raise ValueError("choose a listed spot and at least two trials")
    row = DEVIATIONS_BY_SPOT[spot]
    rng = random.Random(seed)
    lines = [f"{spot} · index {row.index:+d} · {trials} trials per target"]
    for tc in range(row.index - 1, row.index + 2):
        # Target the middle of the floor bucket, avoiding rounding into
        # the preceding bucket when the attainable TC is just below an integer.
        target = tc + 0.5
        if spot == "INSURANCE":
            result = estimate_conditioned_insurance("10,6", target, trials, rng)
            lines.append(f"TC bucket {tc:+d}: insurance EV {result.mean:+.5f} "
                         f"± {2 * result.standard_error:.5f} (2 SE)")
            continue
        player, up = spot.split(" v ")
        cards = player.replace(",", " ").split() if "," in player else None
        if cards is None:
            # Choose a representative non-pair composition for the hard total.
            value = int(player)
            cards = [str(10), str(value - 10)] if value > 11 else [str(value - 2), "2"]
        basic = Action.HIT if row.basic_action == Action.SURRENDER_OR_HIT else row.basic_action
        actions = [basic, row.deviated_action]
        result = compare_conditioned_actions(cards, up, actions, target, trials, rng)
        (a, b), (margin, se) = next(iter(result.paired_differences.items()))
        lines.append(f"TC bucket {tc:+d}, actual mean {result.actual_tc_mean:+.3f}, "
                     f"floor range {result.actual_tc_int_min}..{result.actual_tc_int_max}: "
                     f"{a} minus {b} = {margin:+.5f} ± {2 * se:.5f} (2 paired SE)")
    return lines


def study_surrender(spot: str, trials: int, seed: int) -> list[str]:
    if spot not in SURRENDER_INDICES or trials < 2:
        raise ValueError("choose a surrender spot and at least two trials")
    index = SURRENDER_INDICES[spot]
    player, up = spot.split(" v ")
    cards = ["10", str(int(player) - 10)]
    rng = random.Random(seed)
    lines = [f"Late surrender · {spot} · index {index:+d} · {trials} trials per target"]
    for tc in range(index - 1, index + 2):
        result = compare_conditioned_actions(cards, up, [Action.HIT, Action.SURRENDER_OR_HIT],
                                             tc + 0.5, trials, rng)
        (_, _), (margin, se) = next(iter(result.paired_differences.items()))
        lines.append(f"TC bucket {tc:+d}, actual mean {result.actual_tc_mean:+.3f}: "
                     f"H minus Rh = {margin:+.5f} ± {2 * se:.5f} (2 paired SE)")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spot", default="12 v 4", choices=tuple(DEVIATIONS_BY_SPOT))
    parser.add_argument("--all", action="store_true", help="study every index (slow)")
    parser.add_argument("--surrender", action="store_true", help="study late-surrender indices")
    parser.add_argument("--trials", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.trials < 2:
        parser.error("--trials must be at least 2")
    if args.surrender:
        for spot in SURRENDER_INDICES:
            print("\n".join(study_surrender(spot, args.trials, args.seed)))
    else:
        for spot in ([row.spot for row in DEVIATIONS] if args.all else [args.spot]):
            print("\n".join(study(spot, args.trials, args.seed)))


if __name__ == "__main__":
    main()
