# "What if" step 4b: how much would the weeks no model explains change the answer? (plan, written before building or running it, 2026-12-15)

**Question for the user:** "TrueMix lists weeks no model explains. Is it worth my time to find out what happened?" If treating those weeks as
one-off events changes no channel's ROI, the answer is no, and TrueMix says so.

## Method
1. Take the unexplained weeks from step 2 (every model misses in the same direction by more than 15% and 4x its typical miss).
2. On a temporary copy of the client (the real folder is never changed), add each week as a **one-off event** in `marketing_events`
   (`event_type = "one_off"`, one name per week). New, general input rule in `prepare.py`: every one-off event becomes its own 0/1 control,
   so the models stop trying to explain that week with ads. (A user can later use the same rule for launches, outages, stock-outs.)
3. Re-run the models that have current results (Model 1, Model 2, Model 3, same settings) on the copy.
4. Compare each channel's average ROI before (saved results) and after. A channel "moves" if its estimate changes by more than 20%.
5. Wording: "If those weeks were one-off events, Meta's average ROI would move from 2.4 to 1.9 (Model 1)..." or "No channel's ROI moves more than 20%:
   these weeks don't change the answer." It shows how much the answer **depends on** those weeks, not which answer is right.

Run with `python -m src.measurement.trust [client] [target] --what-if` (adds this to the lift-test estimate). Results: `trust_whatif`.

## How we'll check it (expectations written now)
Heusch has versions with a faulty promotion calendar and the same versions with correct ("perfect") promotions. On the faulty-calendar
versions with at least one unexplained week, using Models 1 and 2 (Model 3 often fails its rules on Heusch and is reported only when it passes):
1. **Towards the better data:** after marking the weeks, a channel's average ROI is closer to the perfect-promotions version's ROI in at least
   60% of channel-model pairs.
2. **Not worse against the truth:** the median error against Heusch's true ROIs does not get worse.
3. **Demo:** no unexplained weeks, so nothing to estimate; reported as such.

No setting (15%, 4x, 20%) is changed to make these come out better; a change needs a written reason here.
