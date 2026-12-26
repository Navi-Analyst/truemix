# Budget planner "we have to cut X%, where?": results

Plan written and committed before the run: `2026-12-23-budget-cut-plan.md` (commit 351e989). Command: `python -m src.benchmark_planner --cut`. Detail: `2026-12-23-budget-cut-results.csv`. Cuts of 5% and 10%, default limits (only cuts; each campaign at most the larger of 10% and twice the cut).

## Pass mark: the suggested cut loses no more revenue than the even cut, in every dataset, at 5% and 10%: NOT PASSED
- **Better than the even cut in 22 of 23 datasets at both sizes.** Typical revenue lost per $1 cut: **suggested 2.06, even 2.90, best possible 2.02** (5%); 2.08 / 2.91 / 2.03 (10%). On the Heusch datasets the suggestion is close to the best possible cut.
- **Worse in 1: the demo.** 5% cut: −$56 a day vs the even cut (1.42 vs 1.26 lost per $1; best 0.98). 10% cut: −$25 a day (1.32 vs 1.29; best 1.04). Every model takes the largest cut from YouTube Awareness, truly the campaign where money works best (true next $1: 1.62, still on the steep part of its S-curve); the same blind spot made the first ±30% planner lose money on the demo (2026-12-16).
- Predicted vs true: demo −$387 to −$416 a day predicted vs −$512 true at 5% (the models expected a smaller loss); on Heusch the models' predictions range from losses to gains (several predict the cut would *raise* revenue), 2–8 times off the truth.

## What the page does (the rule written before the run)
The "Cut budget" mode starts from the **even cut**, lets the user type their own, shows the models' impact range (and the profit change at the client's margin) for both, and says the models couldn't reliably pick where to cut. It does not suggest its own cut. It names the channels What to do says to trim: cutting where the next $1 is below break-even raises profit even though revenue falls (that advice was graded separately).
