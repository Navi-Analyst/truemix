# "What if" step 4a (lift test): results (2026-12-15)

Plan (committed before building it): `2026-12-15-what-if-lift-test-plan.md`. Settings unchanged (4-week holdout, standard error 15%).

**Verdict: both checks met. Against the demo's two real lift tests, the estimate of how much a test narrows the average-ROI range came within
1.5x of what the real test did, slightly on the cautious side (it expects a wider range than the real test gave).**

| Check | Before (no test) | Estimated after | Real test | Ratio |
|---|---|---|---|---|
| 1. Search_Brand, LT-001 (range width / estimate) | 3.03 (0.24-3.02 around 0.92) | 0.51 | 0.40 (2.38-3.57 around 2.96) | 1.28, met |
| 2. Retargeting_DPA, LT-002, scratch run calibrated on LT-002 only | 1.84 (1.01-7.05 around 3.29) | 0.53 | 0.36 (2.16-3.12 around 2.64) | 1.45, met (just) |

Notes:
- Check 2's first comparison run (standard length) failed the convergence rules narrowly (R-hat 1.013, effective sample size 362); repeated with the
  long run (now the default for real clients), it passed (at target_accept 0.95). With the failed run the ratio was 1.42.
- The estimate is centred on the model's own guess, so it says nothing about **where** the answer lands: Search_Brand's real test moved the
  estimate from 0.92 to 2.96. TrueMix says "narrows the range", never "more accurate".
- The real tests have smaller standard errors (about 12%) than the assumed 15%, which explains part of the cautious side.

## Demo result (`python -m src.measurement.trust --what-if`)
Suggested: a lift test on Prospecting_Broad (24% of ad spend). A typical 4-week holdout could narrow its **average** ROI range from 0.63-3.53 to
about 1.06-2.00, but would **barely change its next-dollar ROI** range (0.64-1.81). This matches the design: a holdout informs the average ROI,
a budget-change test the next-dollar ROI, so the second suggestion (a budget test on the same channel) is the one for budget moves.

## Also fixed
Typing only an option (e.g. `--full`, `--what-if`) without a client name treated the option as the client's name (`core/paths.py`).
