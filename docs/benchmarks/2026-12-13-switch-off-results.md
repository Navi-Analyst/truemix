# Switch-off tests: results (2026-12-13)

Plan: `2026-12-13-switch-off-plan.md`. Data: `2026-12-13-switch-off-results.csv`. Ten versions of each setting.

**Verdict: no single data problem explains the failed benchmark. Even with both removed, no model gives reliable ROIs.**
By the plan's rule, what remains is the form of our models, too little independent spend movement, or noise. This test can't tell which.

Median average-ROI error, % of the truth (versions better than the main test). **Bold** = "matters" under the plan's rule.

| Model | Main test | Perfect promotions | Steady spend | Both |
|---|---|---|---|---|
| Priors alone | 53 | 53 | 53 | 53 |
| Model 1 | 334 | **199 (9 of 10)** | 539 (1) | 256 (7) |
| Model 2 | 137 | 102 (6) | 223 (0; refused 6) | 178 (2; refused 2) |
| Model 3, no test* | 120 | 92 (8) | **56 (10 of 10)** | 56 (7) |
| Model 3, LT-001* | 103 | 34 (7) | 36 (7) | 40 (5) |

*Includes runs that failed the convergence rules, so diagnosis only. Passes out of 10 (main / perfect / steady / both):
without a test 1 / 0 / 0 / 0; with LT-001 0 / 4 / 2 / 1.

## Reading it
- **Perfect promotions help but are not a cure.** Model 1's error falls by 40% and is still about twice the true value.
- **Model 3's gain from steady spend is not learning.** Its typical PLA estimate drops from 13.9 to 1.2, which is simply its starting
  assumption (1.15); the truth is 4.3. It stops being misled, but finds nothing.
- **Steady spend makes Models 1-2 worse.** When budgets barely move on their own, there is little to learn from.
- **The lift test is the one thing that worked throughout** (diagnosis only): PLA 4.0 / 4.6 / 3.9 / 4.0 across the four settings,
  against a truth of 4.2-4.3. It did not make Meta or TV reliable.

## What it means for the product
1. Importing promotions is worth doing, but must not be sold as a fix for accuracy.
2. The "can we trust this?" check and lift-test advice matter more than further input questions.
3. A result close to the starting assumption must be shown as "the data didn't tell us", not as a finding.
