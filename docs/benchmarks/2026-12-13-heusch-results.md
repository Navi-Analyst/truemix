# Heusch benchmark: results (2026-12-13)

Plan and pass marks: `2026-12-13-heusch-plan.md` (committed before the 10 new versions ran). Data: `2026-12-13-heusch-results.csv`.

**Verdict: TrueMix did not pass.** Model 3 is not reliable on this data, and Models 1-2 give ROIs far from the truth.

| Pass mark (10 new versions, calendar input) | Result |
|---|---|
| 1. Truth inside Model 3's 90% range at least 80% of the time | **Not met.** Without tests: 67%, from the only run that passed the checks. With LT-001: no run to score. |
| 2. Model 3 without tests beats Model 1 and the priors alone | **Not met.** Error 6.7 on the one scored version. The all-version averages are 11.1 (Model 1) and 1.7 (priors alone). |
| 3. With LT-001: PLA error at most 25%, truth inside in 8 of 10 | **Not met.** No run to score. |
| 4. Hidden-weeks error within 0.5 points of Models 1-2 | **Not judged:** only one run could be scored. |
| 5. Convergence rules pass in at least 9 of 10 | **Not met.** 1 of 10 without tests, 0 of 10 with LT-001. |

## Diagnosis only: all runs, including refused ones (average over 10 versions)

| Input | Model | Avg-ROI error | Error % | Truth inside range | Hidden weeks |
|---|---|---|---|---|---|
| calendar | priors alone | 1.73 | 53% | 100% | - |
| calendar | Model 1 | 11.09 | 382% | 17% | 13.9% |
| calendar | Model 2 | 4.24 | 143% | 43% | 13.3% |
| calendar | Model 3, no test | 4.60 | 131% | 83% | 13.0% |
| calendar | Model 3, LT-001 | 3.19 | 110% | 73% | 12.9% |
| price | Model 1 | 4.52 | 160% | 50% | 11.1% |
| price | Model 2 | 3.43 | 126% | 63% | 10.7% |
| price | Model 3, no test | 2.82 | 85% | 90% | 11.0% |
| price | Model 3, LT-001 | 2.10 | 75% | 83% | 11.1% |

Median estimates on the calendar input, Model 3 without and then with LT-001:
PLA 13.9 -> 4.0 (truth 4.2); Meta 1.2 -> 9.0 (truth 2.9); TV 1.0 -> 1.0 (truth 1.6).

## What it shows
- **No model beats the starting assumptions** on average-ROI error. The data pull the estimates away from the truth.
- **The four models have nearly the same hidden-weeks error** with very different ROIs: good prediction does not show the ROI is right.
- **One lift test corrects the channel it measures** (typical PLA error 232% -> 27%), **and can push another channel further off** (Meta).
- **Better promotion data lowers the error of every model**, but does not fix it.

## Suspected causes (not yet tested)
Spend that rises before promotions and after strong sales; a faulty promotion calendar; a baseline that multiplies while ours adds;
a short, noisy history. Switching these off one at a time would show which matter. The benchmark author's own model over-credits PLA
on the published file too (11.5 against 4.2).

## Correction (added later on 2026-12-13)
Two of Model 2's results above rest on very few usable settings: 3 of 6,000 on the published file (calendar input) and 6 of 6,000
on v02 (price input). Under the rule added afterwards (at least 10) both would be refused. The numbers above are left as first reported.

## Limits
Refused runs are not valid results; they are used above only to look for causes. All versions come from one generator.
No priors or models were changed in response.
