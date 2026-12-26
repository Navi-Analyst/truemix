# Budget planner (roadmap 6): first results on the demo

Plan written and committed before the run: `2026-12-16-budget-planner-plan.md`. Commands: `python -m src.planning.optimizer` then `python -m src.benchmark_planner`. Demo, revenue, default guardrails (±30%, 60% share, highest spend seen, red channels locked; none are red today). Amounts are per day; total spend is about $7,200 a day and revenue about $24,500 a day.

## Check first
Rebuilt true curves reproduce the answer key's next-dollar ROI within 0.1% for all 7 campaigns, so the grading can be trusted.

## Pass mark 1: NOT PASSED
| Plan | Model predicts | True change | Share of the best possible |
|---|---|---|---|
| Model 1 (regression) | +$420 | **+$41** | 12% |
| Model 2 (ridge) | +$499 | **−$411** | −117% |
| Model 3 (PyMC) | +$422 | **−$32** | −9% |
| **Consensus** | +$387 (models: +$34 to +$799) | **−$10** | −3% |
| Best possible under the truth | | +$351 | 100% |

The consensus plan loses about $10 a day (0.04% of revenue) under the truth. That's close to break-even, but the pass mark was "doesn't lose money", so it is not passed.

## Why
- **Direction right for 5 of 7 campaigns:** more for Prospecting_Broad (+$702 true) and Search_NonBrand (+$368); less for Awareness_Spark, PMax_Shopping and Search_Brand (all truly below $1 back on the next dollar).
- **One shared mistake:** all three models agree YouTube_Awareness is weak, so the consensus cuts it by 30% (−$448 true). In truth it's the best place for the next dollar (1.62). YouTube runs in flights and sits on the steep part of an S-curve; no model sees that. **Agreement between models doesn't protect against a mistake they all share** (same lesson as Search_Brand in Models 1–2).
- Retargeting_DPA gets +24% (true next dollar 0.72): still a small true gain (+$111), but money that would earn more elsewhere.
- **Every model is far too optimistic about its own plan:** it predicts +$390 to +$500 a day, while the truth is between −$411 and +$41. A predicted gain must never be shown as a promise.

## What this means (for the owner to decide)
- As built, the planner should not tell a channel manager to move 30% of a budget. The What to do page's cautious rule (grow only where every model's next-dollar range is above $1, by at most 10%) never pointed the wrong way on the demo; the planner's ±30% moves did.
- Any change to the consensus rule now is a change after seeing results: it needs a written reason, and it must also be checked on data we didn't design (Heusch, which has its own answer key), or it would just be tuned to this demo.
