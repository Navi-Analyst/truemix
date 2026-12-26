# Real brands, second round: longer Model 3 runs on brands not used before (plan, written before any run, 2026-12-14)

**Question:** in the first round (`2026-12-13-conjura-results.md`), Model 3 passed its reliability checks for only 7 of 24 brands.
Most refusals were near misses: the chains disagreed slightly (R-hat just above 1.01) or there were too few independent draws
(effective sample size just under 400). Does a **longer run** fix that, **on brands that did not suggest the idea**?

**What changes:** one new run setting, `long`: 4 chains x **2,000** draws after **2,000** tuning steps (the standard run: 1,000 and 1,000).
**Every reliability check stays exactly as frozen** (R-hat ≤ 1.01, effective sample size ≥ 400 including the derived ROIs,
0 divergences, BFMI > 0.3, the one allowed retry at 0.95). No prior, setting or ROI calculation changes.
A longer run makes answers **steadier, not more correct**. It cannot fix divergences: 8 of the 34 first-round refusals had them.

**Brands: every one that meets this rule, no hand-picking** (set after looking at history length, size and spend only, never at results):
"All Territories" series **not used in the first round**; at least 547 days with no gaps (so a year is left after removing 26 weeks);
revenue above 0 on at least 99% of days and above 1,000 a day on average; at least 2 channels with over 5% of spend each;
ad spend between 3% and 60% of revenue. **39 brands.** They are smaller than the first 24 (median revenue about 3,300 a day vs about 14,000),
so their data are noisier, and **we expect Model 3 to pass less often on them than on the first 24.**

**Runs per brand:** as in the first round (Models 1, 2 and 3 on the full history and with the last 26 weeks removed; Models 1-2 without the
promotion input), **plus Model 3's long run** on the full history and with 26 weeks removed. Model 3 runs without lift tests (none exist).

## Pass marks (fixed now)
1. **No crashes.** Every run ends in a result or a plain-English refusal.
2. **Main mark: the long run passes Model 3's reliability checks for at least 80% of brands** (full history).
   The standard run's pass rate on the same brands is reported next to it.
3. **Near misses fixed:** of the brands where the standard run failed **only** on R-hat or effective sample size, the long run passes for at least 75%.
4. **Same answers:** where both runs pass, at least 90% of main-channel average ROIs agree within 1.2x (the same model, just more draws).
5. **The first round's marks, repeated on the new brands** (all models): believable ROIs (80% between 0 and 10), stable with 26 weeks removed
   (70% within 1.5x), predictions better than a simple average (70% of brands). Here Model 3 means the long run, if it passed.

**What happens next, decided now:**
- If mark 2 is met, the owner decides whether `long` becomes the setting for real clients. The demo's frozen results stay as they are.
- If it is missed, we **do not** try an even longer run on these same brands and call it a pass. We report it, and look at what the refused
  brands have in common (size, number of channels, how closely spend follows sales) as input for the "Can we trust this?" check (roadmap 3e).

**No tuning** in response. Bugs that crash a run may be fixed, and are listed in the results.

Run: `python -m src.benchmark_conjura --fresh` (then `--fresh --score`). Data stay on the owner's PC.
