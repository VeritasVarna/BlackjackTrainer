# Project review

## Assessment

The project supports structured terminal practice for basic strategy, Hi-Lo counting and selected index plays. The default six-deck chart is internally consistent with the SVG and has been checked against published expected returns. It remains a study tool. Index precision, realistic table variation and betting practice are the main gaps before it can serve as a comprehensive advantage-play trainer.

## What was checked

- Ran the complete unittest suite successfully (202 tests), including scripted terminal transcripts, deterministic shoes, split limits, counting, persistence, rule profiles, index boundaries, EV calculations and bankroll experiments.
- Ran the 500,000-round simulation sanity check with seed 42. Its calibrated bands passed with 667,403 decisions checked and zero internal mismatches. Those bands and the internal chart comparison detect regressions and do not establish mathematical optimality.
- Compared the SVG's dealer columns and action cells with the default lookup. The audit covers 280 printed cells and 350 cells after expanding the hard-total ranges. `python3 audit_chart.py --svg` repeats the check.
- Rendered the SVG and inspected the layout. The explanatory text in the footer was moved to remove overlap with the labels.
- Compared six-deck S17 and H17 initial non-pair decisions with the published [S17 returns](https://wizardofodds.com/games/blackjack/appendix/9/6ds17r4/) and [H17 returns](https://wizardofodds.com/games/blackjack/appendix/9/6dh17r4/). The comparison used the best available hit, stand, double and surrender return. The remaining differences were the small composition exceptions described below.
- Compared pair decisions with the same source's split-return tables. Published split returns use approximations for other split hands, so this check has that limitation.
- Exercised the CLI practice, reporting, bankroll and index-study paths with scripted input or short runs. All bundled demo scripts ran successfully.

## Corrections and behavior

- Corrected soft 18 against 2 to stand under S17. H17 doubles when allowed and stands otherwise. The SVG already showed the S17 play.
- Added optional six-deck composition practice. After a negative peek, hitting 8,7 against a ten narrowly beats surrender. Under S17, hitting 10,2 against 4 narrowly beats standing. The option applies to original two-card hands and uses full-shoe returns, without solving the current shoe.
- Routed index decisions for pairs played as hard totals through the same logic in live play and bankroll experiments. This includes 5,5 against a ten or ace.
- Offered legal splits of 5,5 so the trainer can mark that choice as a mistake while recommending the hard-10 action.
- Allowed mixed ten-valued ranks to split by default so ten-split indices can be practiced. `--same-rank-tens` models tables requiring matching ranks.
- Changed split dealing to expose the next hand's card only when that hand becomes active. Resplit children are played in table order. This prevents future cards from entering the running count early.
- Revealed the dealer hole card after a player natural, consistently with the trainer's end-of-round reveal policy. The bankroll experiment follows the same policy.
- Added rule metadata to new prompted decisions and a rule-profile breakdown in reports. Older events remain unspecified.
- Added early exit and partial-session saving to the countdown drill. Updated demos and regression fixtures for the revised split sequence.

## Remaining work, in priority order

1. **Validate the index set independently.** The existing studies use sampled count-conditioned shoes, representative compositions and basic-strategy continuation. Many margins are smaller than their uncertainty intervals. Establish rule-specific boundary fixtures with a second method, document rounding and surrender priority, and publish precision targets.
2. **Practice betting decisions.** Add a configurable virtual bet ramp, table minimum and maximum, bankroll constraints, bet timing and feedback. Offer a session mode that follows the learner's choices and reports decision errors and modeled cost. Existing bankroll experiments play the recommended strategy.
3. **Make deck estimation less exact.** The current tray uses visible quarter-deck blocks and gives the running count. Add uncertain visual estimates, configurable precision, missed-card drills and a combined running-count, true-count and decision exercise.
4. **Expand table rules and validation.** Add independently verified profiles for additional surrender, doubling, split and payout rules where useful. Extend composition analysis to split decisions and depleted shoes. The current composition option covers only two initial-hand exceptions.
5. **Improve experiment realism.** Add multi-player card consumption and configurable hole-card exposure, penetration variation, count-estimation error and session costs. Compare strategies over paired shoes where practical and report uncertainty and assumptions.
6. **Improve review and distribution.** Add an explicit practice plan across skills, rule-filtered historical views and data migration for older records. Consider a packaged entry point and a license chosen by the owner.

## Limits

The trainer models a single player, a US-style dealer peek, fixed 3:2 naturals and late surrender when enabled. Index values depend on rules, count conversion and composition. The simulator uses exact unseen-card quantities and a fixed reveal policy. Real tables can differ in procedure, pace, penetration and rules. Results are estimates with variance and cannot establish a real-world advantage or guarantee profit.
