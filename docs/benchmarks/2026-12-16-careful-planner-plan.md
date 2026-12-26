# Careful budget planner: plan and pass marks

Written 2026-12-16, **before the careful versions were built or run**, after the first planner failed its pass mark on the demo (`2026-12-16-budget-planner-results.md`). Owner's decision: keep the planner behind "Show the analysis" for now, and test more cautious versions on the demo **and** on data we didn't design (Heusch), so they aren't tuned to the demo.

## Three versions of the consensus plan (same total budget, same other guardrails)
1. **As built:** each campaign moves at most ±30%; a move is kept only if every model predicts a gain.
2. **Careful:** the same, at most ±10% (the change the next-dollar ROI measures, and the limit the What to do page already uses).
3. **Sure:** careful, **plus** money may move from campaign A to campaign B only if, under every model, B's whole 90% next-dollar range is above A's whole range ("every model is sure B earns more on the next dollar"). This may often move nothing.

Fixed before the run; no other version will be tried on these datasets.

## Datasets and grading
- **Demo** (revenue): true curves rebuilt from truth.json (checked: within 0.1% of true_mroi). "Don't move money yet" channels locked (none today).
- **Heusch:** 22 datasets (reference + 10 new versions × promotions as calendar or as price; PLA, Meta, TV). True steady curve from the notebook's own functions (constant weekly spend run until the carry-over settles). Voters: only models that passed their checks in that dataset (refused Model 3 runs are kept in those test folders for diagnosis, never used). No trust-check locks there (the test folders mix in refused runs), so Heusch is a harder test than a real client would be.
- Gain = true change in daily revenue from the consensus plan. A change smaller than $1 a day counts as zero (rounding).

## Pass mark (for each version)
**The consensus plan never loses money under the truth: gain ≥ 0 on the demo and on all 22 Heusch datasets.**

Also reported: in how many datasets it moves anything; the median share of the best possible gain (same guardrails, truth known); each model's own plan.

## Which version channel managers see
The version that passes everywhere; if several pass, the one with the highest median share of the best possible gain. If none passes, the planner stays behind "Show the analysis", labelled "not yet reliable", and the What to do page's advice is unchanged.
