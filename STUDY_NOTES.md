# Study notes

## Optional composition-dependent exceptions

The default chart remains total-dependent. Enable `--composition` for the six-deck initial-hand exceptions in live play or with `--sim-basic` in bankroll experiments. Under six-deck S17, after the dealer checks a ten upcard and has no blackjack, exact finite-shoe EVs per original wager are approximately

| Player | Hit | Stand | Surrender |
| --- | ---: | ---: | ---: |
| 9,6 | -0.505345 | -0.540408 | -0.500000 |
| 10,5 | -0.503907 | -0.540055 | -0.500000 |
| 8,7 | -0.499763 | -0.536220 | -0.500000 |

For 8,7, hitting beats surrender by about 0.000237 units per wager. This exception is enabled only in the optional composition mode. Reproduce it with `python3 composition_ev.py 8,7 T`. The calculation conditions on a negative peek and optimizes subsequent hit/stand decisions using visible cards.

A second S17 exception is 10,2 against 4, where hitting narrowly beats standing in the published returns. The option applies only to original two-card hands and is unavailable with index play or the existing drills.

The results agree with [Wizard of Odds Appendix 9](https://wizardofodds.com/games/blackjack/appendix/9/6ds17r4/).

## Rule profiles

The six-deck H17 changes were checked against [Wizard of Odds H17 expected returns](https://wizardofodds.com/games/blackjack/appendix/9/6dh17r4/). The comparison grouped initial compositions by total and weighted them by their deal probabilities. It supports the conventional total-dependent profile used here. Split EVs in the reference use an approximation for other split hands.

The S17 no-DAS and no-surrender options use the corresponding action fallbacks and pair changes. Additional independent validation across every composition and every supported deck count remains useful.

## Index studies

The two files in `studies/` show 1,000 conditioned trials per target, seed 42. Reproduce them with

```bash
python3 index_study.py --all --trials 1000 --seed 42
python3 index_study.py --surrender --trials 1000 --seed 42
```

The intervals shown are approximate two-standard-error intervals. Many margins are smaller than their intervals, so these runs cannot establish exact crossover indices. They use representative compositions, a sampled count-conditioned burn pile and basic-strategy continuation. Higher precision and independent methods are needed to validate individual thresholds.

Late surrender is evaluated before hit/stand indices when available. The separate surrender thresholds are approximate Hi-Lo study values. The Illustrious 18 drill uses no-surrender decisions for the surrender-sensitive spots. The live index mode uses the default six-deck S17 profile.

## Simulation limits

Bankroll results assume a single player, fixed rules, no expenses, no table changes and exact observation of exposed cards. The model stops when the player cannot afford one unit. Ruin intervals describe the chosen finite horizon and number of trials. They do not estimate lifetime risk of ruin.
