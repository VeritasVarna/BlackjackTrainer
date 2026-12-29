# Blackjack Strategy Trainer

A standard-library Python terminal trainer for blackjack decisions, Hi-Lo counting and advantage-play study. It provides immediate feedback, focused drills, local progress reports and bankroll experiments. It is an educational simulator and cannot guarantee a profitable game.

## Start

Python 3.10 or newer is required. From the project directory, run

```bash
python3 main.py
python3 main.py --seed 42 --review
python3 main.py --help
```

During play, use `h` to hit, `s` to stand, `d` to double, `p` to split and `r` to surrender when offered. Uppercase `V` shows statistics, `C` shows the count and `Q` quits. POSIX terminals use single-key input by default. `--review` uses line input and pauses between rounds. Piped input also uses line input. `--no-color` and `--no-bell` control feedback.

After a miss, the trainer applies the recommended action and continues. Outcomes therefore do not represent the results of your own decisions. Live play does not track money or ask you to place bets.

## Practice modes

| Command | Purpose |
| --- | --- |
| `python3 main.py --hide-totals --count-quiz` | Practice mental totals and counting. Press `C` to reveal the count. |
| `python3 main.py --deviations` | Practice Hi-Lo indices and insurance with the default strategy. |
| `python3 main.py --drill` | Review strategy exceptions as flashcards. |
| `python3 main.py --drill pairs` | Practice pairs. Other filters are `soft`, `doubles`, `surrender`, `all` and `weak`. |
| `python3 main.py --drill hand` | Practice decisions without dealer resolution. |
| `python3 main.py --drill deviations` | Practice index boundaries. |
| `python3 main.py --drill surrender-indices` | Practice late-surrender boundaries. |
| `python3 main.py --count-drill 2` | Count two decks with a running-count checkpoint every 13 cards. `Q` stops and saves partial progress. |
| `python3 main.py --true-count-drill` | Read a quarter-deck discard tray and calculate floor(TC). |
| `python3 main.py --mastery` | Review drill mastery, response times and live index accuracy by count band. |
| `python3 main.py --bankroll-sim --trials 100 --rounds 500 --seed 42` | Compare flat betting and a count-based ramp. |

Flashcards use previous misses and review intervals to weight practice. Mastery requires at least 10 attempts, 90% accuracy and a five-answer streak. The countdown drill defaults to one deck when no number is given.

## Rules and strategy

The default is six decks, dealer stands on soft 17 (S17), double on the first two cards, double after split (DAS), up to four hands, resplit aces, one card per split ace except a permitted resplit, late surrender and 3:2 naturals. The cut card is at 75% penetration. Ten-valued cards may be split by value by default.

```bash
python3 main.py --decks 8 --no-das --no-surrender --penetration 0.7
python3 main.py --h17
python3 main.py --same-rank-tens
python3 main.py --composition
```

S17 play supports 4–8 decks, optional DAS and late surrender, and penetration from 0.50 to 0.85. H17 requires six decks, DAS and late surrender. `--same-rank-tens` permits a ten-value split only when ranks match. Existing strategy drills use the default profile.

The default chart is total-dependent. Optional `--composition` uses two initial-hand exceptions for six decks. It hits 8,7 against a ten and, under S17, 10,2 against a 4. These small differences come from full-shoe, negative-peek returns and do not solve the exact remaining shoe. The mode cannot be combined with index play. See [study notes](STUDY_NOTES.md).

The [SVG reference](blackjack-basic-strategy-6deck-S17.svg) shows the default total-dependent S17 chart. Run `python3 audit_chart.py --svg` to compare it with the code. Its R cells mean surrender when available and hit otherwise. The SVG does not include count indices or the optional composition exceptions.

Hi-Lo assigns +1 to 2–6, zero to 7–9 and −1 to tens and aces. The running count includes exposed cards. True count divides the running count by unseen cards / 52, with floor rounding for index decisions, including negative values. The simulator uses exact unseen-card quantities instead of a human deck estimate. Split hands receive their next card when they become active. The dealer hole card is revealed at the end of the round, including after a player natural. Index play uses the six-deck S17, DAS, late-surrender, resplit-aces profile. The thresholds in `deviations.py` are study conventions and still need higher-precision independent validation.

## Bankroll experiments

```bash
python3 main.py --bankroll-sim --bankroll 2000 --unit 10 --table-max 100 \
  --ramp=-100:1,1:2,2:4,3:8 --trials 200 --rounds 1000 --seed 42
python3 main.py --bankroll-sim --h17 --sim-basic --trials 100
python3 main.py --bankroll-sim --composition --sim-basic --trials 100
```

Ramp entries are integer TC thresholds and units. Results include mean profit and its standard error, profit percentiles, maximum drawdown, and the fraction of paths unable to afford one unit during the requested horizon, with a Wilson interval. Splits, doubles and insurance are limited by available funds. The flat and ramp experiments use the same seed sequence, though play can diverge as funds and decisions change. The model assumes one player, fixed rules and exact counting. Finite-horizon ruin is distinct from lifetime risk of ruin.

## Progress and reports

Data defaults to `$XDG_DATA_HOME/bj-trainer/` or `~/.local/share/bj-trainer/`. Set `BJ_STATS_HOME` to choose another directory. Play aggregates are stored in `stats.json`, prompted decisions in `decisions.jsonl`, flashcard and skill history in `drill_stats.json`, and countdown sessions in `count_stats.json`. Working-directory legacy files are not imported automatically.

```bash
python3 analyze_stats.py
python3 analyze_stats.py --csv report.csv
python3 analyze_stats.py --audit-phantom-misses
```

Reports separate basic and index decisions and show rule-profile breakdowns for newly logged decisions. Older records may lack a profile. Aggregate basic totals can include automatic natural and peek results without a matching prompted event. `--reset` archives and clears play statistics and the decision log. Drill histories remain separate.

## Verification and study tools

```bash
python3 -m unittest discover -v
python3 audit_chart.py --svg
python3 demo.py
python3 sim_sanity.py 42
python3 ev_oracle.py 10,6 T --actions H S R -n 10000 --seed 42
python3 composition_ev.py 8,7 T
python3 index_study.py --spot '12 v 4' --trials 10000
python3 index_study.py --surrender --trials 10000
```

The simulation sanity check runs 500,000 rounds and checks calibrated statistical bands. Its chart comparison checks internal consistency. `ev_oracle.py` estimates first-action values by Monte Carlo and supports conditioned shoes and insurance. `composition_ev.py` calculates exact non-pair hit, stand and double values after a negative peek, with optimal hit/stand continuation. It excludes split EV. Index studies have sampling error and depend on their continuation policy. See [study notes](STUDY_NOTES.md) and [project review](PROJECT_REVIEW.md) for validation limits and priorities.

## Project layout

- `main.py`, `trainer.py` provide the CLI and interactive play.
- `cards.py`, `hand.py`, `engine.py`, `rules.py` implement the shoe, hands, actions and rules.
- `strategy.py`, `hi_lo.py`, `deviations.py` provide strategy and count decisions.
- `drill.py`, `count_drill.py`, `true_count_drill.py`, `mastery.py` provide practice and review.
- `stats_store.py`, `drill_stats.py`, `stats.py`, `analyze_stats.py` handle local records and reports.
- `bankroll_sim.py`, `ev_oracle.py`, `composition_ev.py`, `index_study.py`, `sim_sanity.py` provide experiments and checks.
- `audit_chart.py` compares the SVG and strategy. `test_*.py` contains regression tests.

## License

No license has been selected. The owner should choose one before granting reuse rights.
