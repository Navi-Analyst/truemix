# Careful budget planner: results

Plan written and committed before the run: `2026-12-16-careful-planner-plan.md`. Command: `python -m src.benchmark_planner --careful` (11 seconds). Detail per dataset: `2026-12-16-careful-planner-results.csv`. 23 datasets: the demo (7 campaigns) and 22 Heusch datasets (PLA, Meta, TV).

## Pass mark: the consensus plan never loses money under the truth
| Version | Loses money in | Moves something in | Median share of the best possible | Worst dataset |
|---|---|---|---|---|
| As built (±30%) | 1 of 23 (the demo) | 23 | 85% | −$10/day |
| **Careful (±10%)** | **0 of 23: PASSED** | 23 | **96%** | +$86/day (the demo) |
| Sure (±10%, only moves every model is sure about) | 0 of 23: PASSED | 20 | 91% | $0 (moves nothing in the demo and 2 Heusch datasets) |

**Chosen by the rule written before the run: "careful".** Both careful versions pass; "careful" captures more of the possible gain. The default guardrail is now ±10% (`config/guardrails/ecommerce.json`).

## Demo (careful)
More for Prospecting_Broad and Search_NonBrand (+10% each), less for Awareness_Spark, Search_Brand and YouTube_Awareness (−10%), PMax_Shopping (−6%) and Retargeting_DPA (−3%). True gain +$86 a day, 46% of the best possible split at ±10% (+$186). The YouTube mistake shared by all models is still there, but at 10% it costs less than the rest gains.

## Honest qualifiers
- **The models still promise far too much.** Demo: +$144 predicted vs +$86 true. Heusch: predictions 2–13 times the true gain (e.g. reference: +$17,800 vs +$2,300 a day). Even the most pessimistic model is usually too optimistic. A predicted gain must never be shown as a promise.
- **Heusch is an easy test for splitting a budget:** 3 channels, and the right direction is usually clear (often 100% of the best possible). Only the demo, with 7 campaigns and a shared mistake, really tested the rule. Both are made-up data; nothing here is checked on a real business.
- In 21 of 22 Heusch datasets only Models 1–2 voted (Model 3 failed its checks there).
- A ±10% limit also limits the gain: about a third of what ±30% could have earned under the truth. That's the price of not losing money when the models share a mistake.
