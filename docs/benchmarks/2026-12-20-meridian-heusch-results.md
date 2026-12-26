# Heusch benchmark, Model 4 (Google Meridian): results (2026-12-20)

Plan and pass marks: `2026-12-20-meridian-heusch-plan.md` (committed before any Meridian run on this data).
Data: `2026-12-20-meridian-heusch-results.csv` (every model, every version, both inputs; refused runs flagged).
Planner: `2026-12-20-meridian-planner-results.csv`. No prior, setting or model was changed in response.

**Verdict: Meridian did not pass.** It samples this data more often than Model 3 (6 of 20 runs vs 1 of 20),
but still not reliably, and where it does, its average ROIs are no closer to the truth than its priors alone.

| Pass mark (10 new versions, calendar input) | Result |
|---|---|
| 1. Truth inside the 90% range for at least 80% of average ROIs | **Not met.** With LT-001: 100% (9 of 9 channels, 3 scored versions). Without a test: 78% (7 of 9, 3 scored versions). |
| 2. Without tests: error below Model 1 and below Meridian's priors alone | **Not met.** On the 3 versions it passed: 5.09, vs Model 1 11.23 (beaten) but Meridian's priors alone 1.62 (not beaten). |
| 3. With LT-001: PLA error at most 25%, truth inside in 8 of 10 | **Not met.** Scored versions: errors 36%, 15%, 9% (average 20%), truth inside 3 of 3; but only 3 of 10 versions could be scored. |
| 4. Hidden-weeks error within 0.5 points of the better of Models 1-2 | **Met on 5 of 6 scored runs.** With LT-001: -1.1, -0.6, -1.1 points (better). Without: -0.8, -0.7, +1.3 points (v10 misses). |
| 5. Convergence rules pass in at least 9 of 10 | **Not met.** 3 of 10 without a test, 3 of 10 with LT-001 (Model 3: 1 and 0). Price input: 2 and 3 of 10. |

Refusals are almost all divergences that survive the approved retry ladder (0.9 -> 0.95 -> long adaptation at 0.95);
a few are low effective sample size or chains that disagree. The published file ("ref") passed without a test
(error 6.18) and was refused with LT-001.

## Diagnosis only: all runs, including refused ones (average over 10 versions)

| Input | Model | Avg-ROI error | Error % | Truth inside | Hidden weeks |
|---|---|---|---|---|---|
| calendar | Meridian priors alone | 1.62 | 47% | 100% | - |
| calendar | Meridian, no test | 5.08 | 131% | 80% | 13.3% |
| calendar | Meridian, LT-001 | 3.92 | 135% | 100% | 12.8% |
| calendar | Model 3, no test | 4.60 | 131% | 83% | 13.0% |
| calendar | Model 3, LT-001 | 3.19 | 110% | 73% | 12.9% |
| calendar | Model 1 / Model 2 | 11.09 / 4.24 | 382% / 143% | 17% / 43% | 13.9% / 13.3% |
| price | Meridian, no test | 2.97 | 82% | 90% | 11.0% |
| price | Meridian, LT-001 | 2.74 | 94% | 90% | 11.2% |
| price | Model 3, no test / LT-001 | 2.82 / 2.10 | 85% / 75% | 90% / 83% | 11.0% / 11.1% |

Median estimates on the calendar input, without and then with LT-001 (truth: PLA 4.2, Meta 2.9, TV 1.6):
- Meridian: PLA 18.2 -> 4.7; Meta 1.2 -> 6.7; TV 1.2 -> 1.1.
- Model 3: PLA 13.9 -> 4.0; Meta 1.2 -> 9.0; TV 1.0 -> 0.9.

**Reading:** the same failure as Model 3, from a different library with different defaults (no channel-type
shape rule, fixed slope 1). Without a test, PLA takes credit that belongs to Meta; the PLA test corrects PLA and
the excess moves to Meta. TV stays at its prior. Price data instead of the faulty promotion calendar lowers every
model's error again. Two independent Bayesian libraries agreeing on this points at the data (steady, demand-driven
spend), not at one model's settings. LT-002 to LT-004 (all on PLA) were not scored separately, as for Model 3.

## Budget planner with Meridian as a fourth voter

`python -m src.benchmark_planner --careful --meridian`: every dataset graded twice, with the 3 usual voters and
with Meridian added where its run passed (7 of 23 datasets: the demo and 6 Heusch versions).
- The 3-voter results reproduce 2026-12-16 exactly (careful: never loses money in 23 of 23; median 96% of the best possible).
- With Meridian: the careful plan still never loses money (23 of 23); the plan changed in 2 datasets
  (v06 and v09, calendar), both for the worse: 100% -> 65% and 100% -> 73% of the best possible.
  Median over all 23: 73% (the shares bunch near 57% and 100%, so two changes swing the median). Total true gain where Meridian voted: $8,852/day vs $10,324/day with 3 voters.
- Demo: unchanged (+$86/day either way).
- **Meridian makes the consensus more cautious, not safer** (the 3-voter plan already never lost money).
  This supports the statistician's advice (2026-12-20 review, #4): keep the planner's voters at 3 for now.
