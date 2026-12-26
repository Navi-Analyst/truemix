# Real brands (Conjura): results (2026-12-13)

Plan: `2026-12-13-conjura-plan.md`. Data: `2026-12-13-conjura-results.csv` (first run, with the crashes: `...-first-run.csv`).
24 real online brands. **There is no answer key, so nothing here shows that an ROI is right.**

**Verdict: not passed (two of five marks missed by the tool as a whole, one more missed by Models 1-2), but more encouraging than the Heusch benchmark.**

| Pass mark | Model 1 | Model 2 | Model 3 (runs that passed its checks) |
|---|---|---|---|
| 1. No crashes | met | met | **Missed:** 23 of 24 brands crashed at first. Fixed; 0 crashes in the repeat. |
| 2. Model 3 passes its checks for 80% of brands | - | - | **Missed:** 7 of 24 (29%) |
| 3. 80% of main-channel ROIs between 0 and 10 | **75%, missed** | 82% | 96% (24 channels) |
| 4. 70% of ROIs within 1.5x after removing 26 weeks | **65%, missed** | **58%, missed** | 82% (17 channels, 5 brands) |
| 5. Beats a simple average for 70% of brands | 22 of 24 | 11 of 14 | 7 of 7 |

Model 2 refused 10 of 24 brands. Median hidden-weeks error: Model 1 20%, Model 2 18%, Model 3 18%.

## Reading it
- **All three predict sales better than a simple average.** That does not make their ROIs right.
- **Most of Model 3's refusals are near misses** (median R-hat 1.010 against a limit of 1.01; effective sample size 423 against 400).
  Sampling takes about 10 seconds, so a longer run is affordable. That would make answers steadier, not more correct.
- **Model 3's good marks rest on few brands,** and its starting assumptions favour ROIs between 0.3 and 5.3, which helps it look believable.
- **For about half of main channels the data taught Model 3 little** (its range is over 70% as wide as the assumption's; includes refused runs).
- **The models often disagree:** within 1.5x of each other for 31 of 51 channels (Models 1 and 2), 11 of 24 (1 and 3), 8 of 15 (2 and 3).
- **Model 1's ranges are too narrow:** after removing 26 weeks, the new estimate was inside its range for only 51% of channels.
- **Leaving out the discount input changed little:** 85% (Model 1) and 96% (Model 2) of ROIs stayed within 1.5x.

## Next
Try a longer Model 3 run. Judge it on brands not used here, so the fix is not graded on the data that suggested it.
