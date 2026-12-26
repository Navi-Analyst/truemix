# Heusch benchmark: test plan (written before any model was run, 2026-12-13)

**Question:** do TrueMix's models find the right ROIs on data we did not design?

**Source:** Heusch (2026), arXiv 2608.21130, notebook at github.com/niklas-heusch/mmm-materials (commit b7bc84c).
The notebook is downloaded, not copied into this repository (the pages we read state no licence for the code).
Weekly, 156 weeks, three channels: PLA (Google Shopping), Meta, TV. True average ROIs in the published file: 4.20 / 2.90 / 1.56.

**Why it is hard:** budgets follow past sales, spend ramps up before promotions, the promotion calendar misses 30% of sales
and flags 15% of normal weeks by mistake, and ads are only 19% of sales (our demo: 50%).
The author's own Bayesian model gives PLA 11.5 (range 6.9-15.7) against a true 4.2.

**Datasets:** the published file, plus 10 new versions (seeds 1-10). Reason: one file gives only 3 ROIs to score, and it has
a flaw: PLA's random spend changes and the product-quality shocks reuse the same random numbers (correlation 1.0).
The 10 versions give every random process its own numbers. Nothing else changes. Pass marks use the 10 versions;
the published file is reported separately.

**What the models are given** (only what the author lists as observable):
- weekly sales and spend, weeks dated from Monday 2 January 2023;
- input A, "calendar": the (faulty) promotion calendar, with each flagged week's discount read from the observed price. **Main test.**
- input B, "price": the week's discount from the observed price for every week, whatever the calendar says;
- channel types from the normal defaults: PLA = shopping (concave), Meta = prospecting (S allowed), TV = TV (S allowed);
- all priors as frozen, and 8 weeks of carry-over because TV is present (already written in the frozen priors, not built until now).

**Lift tests:** the author's four PLA go-dark geo tests (weeks 20, 55, 100, 140). Extra sales are counted over the 4 test weeks
plus 8 weeks after; the standard error comes from the known noise of the design. Model 3 learns from LT-001 only;
the other three stay independent.

**Runs:** Models 1, 2, 3 without tests, 3 with LT-001; each on inputs A and B. A Model 3 run that fails the
convergence rules counts as "refused" and is not scored.

## Pass marks (10 versions, input A)
1. Model 3, with and without the test: the truth is inside the 90% range for at least 80% of average ROIs.
2. Model 3 without tests: average-ROI error lower than Model 1's AND lower than the priors alone.
3. Model 3 with LT-001: PLA error at most 25%, and the truth inside its range in at least 8 of 10 versions.
4. Hidden-weeks error within 0.5 points of the better of Models 1-2.
5. Convergence rules pass in at least 9 of 10 versions.

Reported, not judged: next-dollar ROI (truth = replaying the last 13 weeks with 10% more spend), campaign ranking, input B.

**No tuning:** priors and models are not changed in response to these results. Any later change is a new, dated test.
