# Budget planner: "where should my next 5% go?" — plan and pass mark

Written 2026-12-16, **before this mode was built or run** (owner's request: own limits per channel, a "next 5%" mode, the impact on the target).

## What the mode does
The total budget rises by a chosen share (default 5%). Only additions: no campaign is cut. Each campaign can still rise at most its limit (default +10%, or the user's own limit; locked campaigns get nothing), never above the most it has spent, never above 60% of the new total.
- **Suggested split (consensus):** start from spreading the extra money in proportion to today's budgets (what a manager would do without a model), then move slices between campaigns while **every** model expects a higher result (maximise the most pessimistic model's gain, as in the careful planner).
- The user can also type their own split; the page shows each model's expected impact for both.

## Grading (true curves, same datasets as the careful planner)
Demo (revenue, 7 campaigns; true curves from truth.json) and the 22 Heusch datasets (only models that passed their checks vote). Extra budget +5%, default limits.

**Pass mark:** the suggested split earns, under the truth, **at least as much as the proportional spread** in every dataset (a difference under $1 a day counts as equal).

Also reported: true extra revenue per extra $1 for the suggested split, the proportional spread and the best possible split (truth known, same limits); the models' predicted extra revenue vs the truth.

## If it doesn't pass
The page offers only the proportional spread plus the user's own split (with the models' impact ranges), and says the models couldn't reliably pick where extra money goes.
