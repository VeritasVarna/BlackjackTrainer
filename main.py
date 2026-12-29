"""Main entry point for the blackjack basic strategy trainer."""

import argparse
import random
import sys
import json
from dataclasses import replace

from bankroll_sim import SimConfig, parse_ramp, run_experiment
from drill import DRILL_MODES, run_drill, run_hand_drill, run_deviation_drill
from count_drill import run_count_drill
from mastery import mastery_report
from rules import RuleConfig
from trainer import create_trainer
from true_count_drill import run_true_count_drill


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Blackjack Basic Strategy Trainer"
    )
    parser.add_argument(
        '--seed',
        type=int,
        default=None,
        help='Random seed for reproducible deals'
    )
    parser.add_argument(
        '--hide-totals',
        action='store_true',
        help='Hide player totals during decisions for mental math practice',
    )
    parser.add_argument(
        '--review', action='store_true',
        help='use line input and pause for Enter between rounds',
    )
    parser.add_argument('--no-color', action='store_true', help='disable ANSI color output')
    parser.add_argument('--no-bell', action='store_true', help='disable the miss alert bell')
    parser.add_argument('--count-quiz', action='store_true',
                        help='hide the running count until uppercase C is pressed')
    parser.add_argument('--deviations', action='store_true',
                        help='enable Hi-Lo index plays and insurance decisions')
    parser.add_argument('--drill', nargs='?', const='exceptions', choices=DRILL_MODES,
                        help='run a strategy flashcard drill (default filter: exceptions)')
    parser.add_argument('--count-drill', nargs='?', const=1, type=int, metavar='N',
                        help='run a Hi-Lo countdown drill with N decks (default: 1)')
    parser.add_argument('--true-count-drill', action='store_true', help='estimate decks and true count')
    parser.add_argument('--mastery', action='store_true', help='show drill and index mastery')
    parser.add_argument('--bankroll-sim', action='store_true', help='compare flat and count-based betting')
    parser.add_argument('--decks', type=int, choices=range(4, 9), default=6)
    parser.add_argument('--penetration', type=float, default=0.75)
    parser.add_argument('--no-das', action='store_true')
    parser.add_argument('--no-surrender', action='store_true')
    parser.add_argument('--same-rank-tens', action='store_true',
                        help='allow ten-value splits only when ranks match')
    parser.add_argument('--composition', action='store_true',
                        help='use six-deck initial-hand composition exceptions')
    parser.add_argument('--h17', action='store_true', help='dealer hits soft 17 (6D DAS LS)')
    parser.add_argument('--bankroll', type=float, default=1000)
    parser.add_argument('--unit', type=float, default=10)
    parser.add_argument('--table-max', type=float, default=80)
    parser.add_argument('--rounds', type=int, default=500)
    parser.add_argument('--trials', type=int, default=100)
    parser.add_argument('--ramp', default='-100:1,1:2,2:4,3:8',
                        help='TC:units thresholds for bankroll simulation')
    parser.add_argument('--sim-basic', action='store_true', help='use basic strategy in simulation')
    
    args = parser.parse_args()

    modes = sum((args.count_drill is not None, args.drill is not None,
                 args.true_count_drill, args.mastery, args.bankroll_sim))
    if modes > 1:
        parser.error("choose only one practice or report mode")
    if not 0.5 <= args.penetration <= 0.85:
        parser.error("--penetration must be between 0.5 and 0.85")
    rules = RuleConfig(num_decks=args.decks, s17=not args.h17, das=not args.no_das,
                       surrender=not args.no_surrender, penetration=args.penetration,
                       split_tens_by_value=not args.same_rank_tens,
                       composition_dependent=args.composition)
    if args.h17 and (args.decks != 6 or args.no_das or args.no_surrender):
        parser.error("--h17 requires 6 decks, DAS and late surrender")
    if args.composition and (args.decks != 6 or args.deviations):
        parser.error("--composition requires six decks and cannot be combined with --deviations")
    default_rules = rules == RuleConfig()
    if args.deviations and (args.decks != 6 or args.no_das or args.no_surrender or args.h17):
        parser.error("--deviations requires 6 decks, S17, DAS and late surrender")
    if not default_rules and (args.drill is not None or args.count_drill is not None):
        parser.error("existing drills use default rules; use rule options with play or simulation")
    if args.mastery:
        print(mastery_report())
        return
    if args.true_count_drill:
        run_true_count_drill(rng=random.Random(args.seed), decks=args.decks)
        return
    if args.bankroll_sim:
        if args.composition and not args.sim_basic:
            parser.error("--composition requires --sim-basic in bankroll simulations")
        try:
            config = SimConfig(bankroll=args.bankroll, unit=args.unit, table_max=args.table_max,
                               rounds=args.rounds, trials=args.trials, ramp=parse_ramp(args.ramp),
                               indices=not args.sim_basic, rules=rules)
            config.validate()
            results = {"flat": run_experiment(replace(config, ramp=((-100, 1),)), args.seed or 0),
                       "ramp": run_experiment(config, args.seed or 0)}
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(results, indent=2))
        return

    if args.count_drill is not None and args.drill is not None:
        parser.error("--count-drill and --drill cannot be used together")
    if args.count_drill is not None:
        if args.count_drill <= 0:
            parser.error("--count-drill must be a positive deck count")
        run_count_drill(args.count_drill, rng=random.Random(args.seed))
        return

    if args.drill is not None:
        if args.drill == "hand":
            run_hand_drill(rng=random.Random(args.seed),
                           no_color=args.no_color, no_bell=args.no_bell)
            return
        if args.drill in {"deviations", "surrender-indices"}:
            run_deviation_drill(rng=random.Random(args.seed),
                                no_color=args.no_color, no_bell=args.no_bell,
                                surrender_only=args.drill == "surrender-indices")
            return
        run_drill(args.drill, rng=random.Random(args.seed),
                  no_color=args.no_color, no_bell=args.no_bell)
        return
    
    options = {} if default_rules else {"config": rules}
    trainer = create_trainer(seed=args.seed, hide_totals=args.hide_totals,
                             review=args.review, no_color=args.no_color,
                             no_bell=args.no_bell, count_quiz=args.count_quiz,
                             deviations=args.deviations, **options)
    trainer.run()


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nPractice stopped.")
