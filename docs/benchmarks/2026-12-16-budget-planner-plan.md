# Budget planner (roadmap 6): design and pass marks

Written 2026-12-16, **before the planner was built or run**. Any change after seeing results needs a written reason here.

## What it answers
"With the same total budget, how should I split it across campaigns?" It moves money between campaigns. It never raises or cuts the total (that needs the profit margin, review #9, later).

## Inputs (saved tables only; no model is re-run)
- `response_curves`: each model's steady daily result at each daily spend level.
- `ads_daily`: today's spend = each campaign's average daily spend over the last 91 days (the same window as the next-dollar ROI). Highest spend seen = the highest 4-week average daily spend in the history.
- `trust_check`: campaigns with a red light are **locked** at today's spend.
- Guardrails: the business profile (`guardrails`), overridden by `settings.json` → `guardrails`.

## Guardrails (defaults, from CLAUDE.md "Optimizer guardrails")
1. The total stays the same.
2. Each campaign moves at most ±30% from today.
3. A minimum per campaign (`floors`, by campaign; none by default).
4. No campaign above 60% of the total.
5. No campaign above the highest spend it has ever had (4-week average), so curves are never read where there is no data.
6. Red-light campaigns don't move ("don't move money on this until it's resolved").

Every limit a campaign hits is written in `guardrail_applied`, in plain words.

## Plans
- **One plan per model** (regression, ridge, pymc_mmm): the split that gives the highest total result on that model's own curves. Method: start at today's split and repeatedly move a slice of money from one campaign to another whenever that raises the total, with shrinking slices ($ steps from 10% of the smallest campaign down to $1/day). This works for S-shaped curves too, and stays close to today when nothing clearly helps.
- **Consensus plan:** the same moves, but a move is kept only if it raises the result under **every** model (the plan that does best for the most pessimistic model). So money moves only where the models agree. The uncalibrated twin of Model 3 is not a separate voter (it's the same model without the lift test).
- `expected_change` = the change in daily result the model predicts for the whole plan; the consensus plan also shows the lowest and highest of the models' predictions.

## Pass marks (demo, revenue), graded on the TRUE curves from truth.json
The true curve per campaign is rebuilt from the answer key (steady daily spend s → scale × Hill(s / (1 − decay))). Check first: the rebuilt curves reproduce `true_mroi` within 2%.

1. **The consensus plan doesn't lose money under the truth** (true gain ≥ 0). Main pass mark.
2. Every guardrail holds in every plan (automatic tests).
3. **Reported, not targets:** each model's plan's true gain vs its own predicted gain (expected: optimistic; Model 2 ranks campaigns roughly backwards, so its plan may lose money); the best possible gain under the truth with the same guardrails, and the share of it the consensus plan captures.

## Not in this step
Changing the total budget (needs the profit margin); uncertainty within a model's curve; the app page (next step, after the owner sees these numbers).
