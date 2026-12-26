# Real brands (Conjura): test plan (written before any model was run on them, 2026-12-13)

**Question:** does TrueMix hold up on real company data? This data has **no answer key**. It can show that TrueMix breaks,
disagrees with itself or gives unbelievable numbers. It cannot show that an ROI is right.

**Source:** Anderson (2024), Conjura MMM dataset, figshare 10.6084/m9.figshare.25314841.v3, CC BY 4.0. Kept on the owner's PC; not in this repository.

**Brands: every one that meets this rule, no hand-picking** (set after looking at history, gaps and spend only):
"All Territories" series; at least 730 days with no gaps; revenue above 0 on at least 99% of days and above 5,000 a day on average;
at least 3 channels with over 5% of spend each; ad spend between 3% and 60% of revenue.

**What the models get:** revenue after discounts (all purchases); daily spend per channel, small channels included; each day's average
discount rate as the promotion input. Caution: the dataset's authors warn that discounts are only known for completed purchases,
so this input partly reflects sales themselves. No lift tests exist, so Model 3 runs without them. Default settings and frozen priors.

**Runs per brand:** Models 1, 2 and 3 on the full history; the same again with the last 26 weeks removed (stability);
Models 1-2 without the promotion input (does a missing calendar matter?).

## What we expect from a trustworthy tool
1. **No crashes.** Every run ends in a result or a plain-English refusal.
2. **Model 3 passes its reliability checks** for at least 80% of brands.
3. **Believable:** at least 80% of average ROIs on main channels (over 5% of spend) are between 0 and 10.
4. **Stable:** with 26 weeks removed, at least 70% of main-channel ROIs stay within 1.5x of the full-history estimate.
5. **Useful predictions:** hidden-weeks error lower than simply repeating the average of the previous 13 weeks, for at least 70% of brands.

Reported, not judged: agreement between models, data-quality flags, and how far ROIs move without the promotion input.

**No tuning** in response. Bugs that crash a run may be fixed, and are listed in the results.

## Bugs fixed after the first run (2026-12-13)
Model 3 crashed on 23 of 24 brands (46 of 48 runs), so **pass mark 1 (no crashes) is missed** and stays missed. First-run results are kept in
`2026-12-13-conjura-results-first-run.csv`. Both causes are ordinary situations that our demo never contained:
- a channel with no spend in the last 13 weeks (paused): it now gets an average ROI, but no next-dollar ROI;
- a channel with no spend in the training weeks: it is now left out of Model 3, with a note.

No prior, setting or ROI calculation was changed. Only the crashed Model 3 runs are repeated.
