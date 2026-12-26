# "What if" step 4a: how much would a lift test narrow a channel's ROI? (plan, written before building or running it, 2026-12-15)

**Question for the user:** "If I ran the lift test TrueMix suggests, how much would I learn?" We can't promise a more *accurate* answer
(only the test itself can show that), but we can estimate how much the test would **narrow the range** of the channel's ROI.
This is the standard way to value an experiment before running it (the expected result of the test, fed back into the model).

## Method
1. Fit Model 3 as it is today (same lift tests as the saved run). This is "before".
2. Design the test TrueMix would suggest: a **4-week holdout** on the channel at its usual weekly spend (average of the last 13 training weeks
   with spend). For a holdout the spend change is minus that spend.
3. Assume the test comes back with **the model's own current best guess** (the median lift Model 3 implies for that spend), with a
   **standard error of 15% of that lift** (a well-run test; the demo's tests have 12%). Centring on the model's own guess means the
   estimate shows how much the range *narrows*, not where the answer moves; the real test can of course move it.
4. Refit Model 3 with that one extra test row ("after"), same priors, same run length, same convergence rules.
5. Report, for the channel: average ROI and next-dollar ROI, estimate and 90% range, before and after. Wording: "a typical 4-week test could
   narrow the average ROI range from A-B to about C-D". If the "after" run fails the convergence rules, say the estimate isn't reliable.

Only the top-3 list's lift-test channel is estimated (one extra pair of runs, about 2-4 minutes on the owner's PC). Run on request:
`python -m src.measurement.trust [client] [target] --what-if`. Results: `trust_whatif` table.

## How we'll check it (expectations written now)
The demo has two real lift tests, so the estimate can be compared with what a real test actually did to the range:
1. **Search_Brand / LT-001:** from the uncalibrated Model 3, the estimated "after" range width, as a share of its estimate, is within 1.5x of
   the real calibrated Model 3's (2.38-3.57 around 2.96, i.e. 0.40).
2. **Retargeting_DPA / LT-002 (on a scratch copy only; the demo keeps LT-002 independent):** the same comparison against a Model 3
   calibrated on LT-002 alone.
3. The estimate is reported as narrowing, never as accuracy. Heusch is not used: its calibrated runs failed the convergence rules.

No setting (4 weeks, 15%) is changed to make these come out better; a change needs a written reason here.
