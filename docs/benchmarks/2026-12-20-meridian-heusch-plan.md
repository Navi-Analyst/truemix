# Heusch benchmark for Meridian (Model 4): test plan (written before any Meridian run on this data, 2026-12-20)

**Question:** does Google Meridian, set up exactly as frozen on 2026-12-18 (CLAUDE.md "Model 4"), find the right
average ROIs on data we did not design? Same data, inputs and pass marks as Model 3's Heusch test
(`2026-12-13-heusch-plan.md`), so the two models can be compared like for like.

**Data:** the same Heusch (2026) datasets already on this PC (`benchmarks/heusch/clients/`, not in the repository):
the published file ("ref", reported separately) and the 10 new versions v01-v10 (pass marks), each with
input A "calendar" (the faulty promotion calendar; **main test**) and input B "price" (discount from the observed price).
Nothing in the data is changed or re-generated.

**What Meridian is given:** the same weekly tables as Models 1-3. Frozen settings, unchanged:
ROI prior LogNormal(0.2, 0.9); Hill slope fixed at 1; Meridian's default half-point; carry-over Beta(1, 3),
normalised, **max_lag 7 because TV is present** (8 weekly weights, as frozen); controls Normal(0, 1), noise HalfNormal(1);
promotions as a non-media treatment, TruncatedNormal(0, 0.2, 0, 1); constant baseline (knots 1); revenue.
Checked before writing this plan (no model fitted): v01_calendar becomes a valid job with 3 channels, max_lag 7,
143 training weeks + 13 hidden.

**Lift tests:** as for Model 3. The calibrated run learns from LT-001 only (the PLA go-dark test at week 20): PLA's ROI prior
becomes LogNormal(ln measured ROI, relative standard error) over the test's 4 weeks (v01: measured 3.77, sd 0.28).
LT-002 to LT-004 stay independent. Known difference: the test counts extra sales over the 4 test weeks plus 8 after,
while Meridian applies the prior to the ROI over the 4 test weeks; this is the frozen design and is not adjusted here.

**Runs:** `meridian_mmm_uncalibrated` (no test) and `meridian_mmm` (LT-001), on both inputs, for ref and v01-v10
(44 runs). Run settings: the frozen full run (4 chains, adapt 1,000, burn-in 500, keep 1,000, target acceptance 0.9),
with the frozen retries for divergences only: 0.95, then the long adaptation at 0.95. Seed fixed.
A run that fails any convergence rule counts as **refused** and is not scored (its numbers are kept in the
test folder for diagnosis only, as for Model 3). Order: calendar input first (the pass marks), then price.

## Pass marks (10 new versions, calendar input): the same five as Model 3
1. Meridian, with and without the test: the truth is inside the 90% range for at least 80% of average ROIs.
2. Meridian without tests: average-ROI error lower than Model 1's AND lower than Meridian's priors alone.
3. Meridian with LT-001: PLA error at most 25%, and the truth inside its range in at least 8 of 10 versions.
4. Hidden-weeks error within 0.5 points of the better of Models 1-2 (same full weeks, `compare.weekly_holdout`).
5. Convergence rules pass in at least 9 of 10 versions (each of the two runs judged separately).

Reported, not judged: next-dollar ROI (truth = replaying the last 13 weeks with 10% more spend), channel ranking,
input B, the published file, Meridian next to Model 3 on the same versions, LT-002 to LT-004 as independent checks.

**Afterwards:** the careful budget planner's benchmark (`python -m src.benchmark_planner --careful`, demo + 22 Heusch
datasets) is re-run with Meridian as a fourth voter where its run passed, and reported next to the 3-voter result.

**No tuning:** no prior, setting or model is changed in response to these results. Any later change is a new, dated test.
