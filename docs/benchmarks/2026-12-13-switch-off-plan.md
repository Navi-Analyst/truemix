# Switch-off tests: plan (written before any of these runs, 2026-12-13)

**Question:** which problem in the Heusch data does the damage? We remove one at a time and re-run the same models, unchanged.

| Setting | What changes from the main test ("calendar") |
|---|---|
| **perfect** | The models get the true promotion calendar and true discounts. The sales and spend data are unchanged. |
| **steady** | Spend no longer reacts: no increase before promotions, no budget change after good or bad quarters, no chasing of recent sales. The promotion calendar is still faulty. |
| **both** | Both of the above. |

Kept in all of them: mild seasonal spend planning, the TV bursts (the late-year one overlaps our Christmas flag), hidden swings
in demand, and a baseline that multiplies while our models add.

**Data:** the same 10 versions (seeds 1-10). In "steady" and "both" the spend differs, so sales and true ROIs shift slightly;
each is scored against its own truth.

**Measure:** per version, the average over the 3 channels of the average-ROI error in % of the truth, compared with the same version
in the main test.
- A switch **matters** for a model if the median error falls by at least a quarter AND it improves in at least 8 of 10 versions.
- Also reported: how often the truth is inside the range, hidden-weeks error, and how often Model 3 passes its checks.
- **Models 1-2 are the main evidence.** Model 3's refused runs are shown for diagnosis only, and labelled so.

**If "both" still fails,** the cause is in what remains: the form of our models, too little independent spend movement, or noise.

These settings are not available for a real client. They show the most that better inputs could gain; they are not new accuracy claims.

## Change made during the run (2026-12-13)
The first attempt crashed after 5 of 30 sets: on v02 "steady", none of Model 2's 6,000 settings gave every channel a positive
effect. Model 2 now refuses, in plain English, when fewer than 10 settings survive; its method is unchanged. A refused version
counts as "not better". No results had been scored when this was decided.
