# Budget planner "where should my next 5% go?": results

Plan written and committed before the run: `2026-12-16-extra-budget-plan.md`. Command: `python -m src.benchmark_planner --extra`. Detail: `2026-12-16-extra-budget-results.csv`. Extra budget +5%, default limits (only additions, at most +10% per campaign).

## Pass mark: the suggested split earns at least as much as spreading the money evenly, in every dataset: NOT PASSED
- Better than the even spread in **22 of 23** datasets; typical extra revenue per extra $1: **suggested 3.53, even 2.88, best possible 3.74**. Demo: 1.29 vs 1.21 (best 1.49).
- **Worse in 1:** Heusch v05 with the faulty promotion calendar: −$400 a day vs the even spread (2.56 vs 2.85 per extra $1). The models moved money away from PLA (truly the best channel, 3.84 per extra $1) into Meta (2.65). The same dataset with price data instead of the calendar was fine (3.36). A wrong promotion calendar can point the suggestion the wrong way.
- Predicted vs true: demo +$521 to +$606 a day predicted vs +$466 true; Heusch predictions 2–7 times the truth.

## What the page does (the rule written before the run)
The "Add budget" mode offers the **even spread** as the starting split and lets the user type their own; it shows the models' impact range for both and says the models couldn't reliably pick where extra money goes. It does not suggest its own split. The "same budget" mode (careful ±10%, passed on 23 of 23) is unchanged.
