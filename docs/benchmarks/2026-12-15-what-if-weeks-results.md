# "What if" step 4b (unexplained weeks): results (2026-12-15)

Plan (committed before building it): `2026-12-15-what-if-weeks-plan.md`. Data: `2026-12-15-what-if-weeks-results.csv`. Settings unchanged.

**Verdict: both checks met. On the Heusch versions with a faulty promotion calendar, marking the weeks no model explains as one-off events
moved the answers towards what the correct promotions give, and halved Model 1's error against the truth.**

| Check | Result |
|---|---|
| 1. ROI closer to the perfect-promotions version's ROI (at least 60% of channel-model pairs) | **Met:** 44 of 54 (81%): Model 1 26 of 30, Model 2 18 of 24 |
| 2. Median error against the true ROIs not worse | **Met:** 234% before, 123% after (Model 1 347% -> 210%; Model 2 69% -> 69%) |
| 3. Demo | No unexplained weeks, so nothing to estimate |

All 10 faulty-calendar versions had unexplained weeks (4-10 each). In 72% of channel-model pairs an ROI moved more than 20%, so TrueMix would
say "finding out what happened is worth it". Model 3 gave no reliable answer here (it passed its rules in only one version before, and not
after the change), so these results are Models 1-2 only.

On a real brand tried first (1456bfb1, 2 unexplained weeks), no ROI moved more than 20% (largest 18%), so TrueMix says those weeks
don't change the answer much: the step also tells users when a question is *not* worth their time.

## What it means
- The unexplained weeks are a real signal of missing information, and marking them helps even before the user explains them.
- This is still not proof on real data: Heusch's missing information is promotions by design.
- New general input rule: a `one_off` event in `marketing_events` (a launch, outage, stock-out) becomes its own control in every model.
