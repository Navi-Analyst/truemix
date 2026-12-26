# Real brands, second round: results (2026-12-14)

Plan (committed before any run): `2026-12-14-conjura-long-plan.md`. Data: `2026-12-14-conjura-long-results.csv`.
39 real online brands not used in the first round; 390 model runs. **There is no answer key, so nothing here shows that an ROI is right.**

**Verdict: the longer run does what it was meant to do (marks 1-4 met). The tool as a whole still does not pass (mark 5 partly missed):
on these smaller brands, no model predicts sales clearly better than a simple average.**

| Pass mark | Result |
|---|---|
| 1. No crashes | **Met:** 0 of 390 runs |
| 2. Long run passes Model 3's checks for 80% of brands | **Met:** 36 of 39 (92%); the standard run 29 of 39 (74%). With 26 weeks removed: long 30 of 39 (77%), standard 20 of 39 |
| 3. Near misses fixed for 75% | **Met:** 8 of 8 |
| 4. Same answers where both pass (90% within 1.2x) | **Met:** 134 of 134 main channels (largest gap 1.08x) |
| 5a. ROIs between 0 and 10 (80%) | Model 1 **67%, missed**; Model 2 90%; Model 3 (long) 93% |
| 5b. Stable with 26 weeks removed (70% within 1.5x) | Model 1 **63%, missed**; Model 2 **55%, missed**; Model 3 (long) 82% |
| 5c. Beats a simple average for 70% of brands | **All missed:** Model 1 19 of 39; Model 2 13 of 20; Model 3 (long) 20 of 36 |

Median hidden-weeks error: Model 1 40%, Model 2 29%, Model 3 (long) 29%; simply repeating the previous 13 weeks' average: 33%.
Model 2 refused 19 of 39 brands. The long run's 3 remaining refusals are divergences, which more draws cannot fix (as the plan said).

## Reading it
- **The longer run works as intended:** it turns near misses into passes and gives the same answers. That makes answers steadier, not more correct.
- **Passing the checks was easier on these small brands for a worrying reason:** Model 3's ranges are much wider here (median 2.5x the estimate,
  vs 1.5x in the first round). With noisy data the model stays close to its starting assumptions, and assumptions are easy to sample.
  So "passed its checks" must always be shown together with "how much the data taught us".
- **Predictions on small brands are weak:** errors of about 30-40% a week, no better than a simple average. In the first round (larger brands),
  every model beat the average. Brand size is the clearest difference between the two rounds.
- **Model 3 (long) is the most believable and the most stable** of the three, but partly because its assumptions keep ROIs in a sensible range.

## What this means for TrueMix
- The longer run is a cheap fix (sampling takes seconds per brand either way: median 9 s long, 15 s standard); whether it becomes the setting for real clients is the owner's decision.
- The "Can we trust this?" check (roadmap 3e) should warn when a business is small or noisy: weak predictions, wide ranges, results that mostly
  repeat the assumptions. On such data TrueMix should say so plainly and suggest a lift test, rather than show confident-looking ROIs.
