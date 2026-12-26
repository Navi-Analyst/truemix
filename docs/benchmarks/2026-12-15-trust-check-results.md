# "Can we trust this?" check, step 1 (data only): results (2026-12-15)

Plan (committed before running it on any data): `2026-12-15-trust-check-plan.md`. Data: `2026-12-15-trust-check-results.csv`.
Run on 116 datasets: the demo, 52 Heusch versions, 24 + 39 real brands. No errors. No limit was changed after seeing results.

**Verdict: it catches the data problems it was built for (steady spend, twin channels, small channels, short or noisy data),
but on its own it does not tell which of the larger channels the models will learn little about. That needs step 2 (checks after the models).**

| Expectation | Result |
|---|---|
| 1. Heusch steady-spend versions flagged more on spend variation | **Met:** 67% of channels red (spend varies 11% of its average) vs 0% with normal spend (42%) |
| 2. Smaller real brands get more business warnings | **Met:** 49% of brands vs 17% (sales noise: median 7.7% vs 5.7%; 36% vs 0% over the 10% limit) |
| 3. Amber or red more often where Model 3's data taught it little | **Met only because of small channels:** 69% vs 34% overall, but for channels with at least 3% of spend 31% vs 33% (no link), and 13% vs 12% without the sale-week rule (first run, before the sale-week fix: 66% vs 18%; 25% vs 17%) |
| 4. Demo: Search_Brand's light, reported as it comes out | Amber (spend varies 24% of its average, limit 30%), like 3 other campaigns |

## Reading it
- **Useful as a data check:** it names concrete problems with a fix (run a budget test, group twin channels, add the promotions file).
- **Not a reliability forecast for larger channels:** whether the data teach the model anything depends on more than these simple
  measures. The "how much the data taught us" ratio after Model 3 is the better signal, so step 2 should put it on every result.
- **The sale-week rule misfired on the real brands and was fixed** (owner approved; reason in the plan). The promotion input is an average
  discount above zero almost every day, so the old rule could only check the 72 channels of brands with some no-discount weeks, and flagged
  58-67% of them against meaningless "other weeks". Now a sale week is one whose discount is at least 5 points above the brand's median week:
  it checks 319 real channels and flags 24% (round 1) and 31% (round 2), where spend really jumps in discount spikes. Demo: 0 of 7 either way.
- **Every real brand gets "no lift tests"** (true: the dataset has none). Heusch's "ads vs sales" warning (38%) reflects its low ad budgets.

## Next
Step 2: checks after the models (data taught little, models disagree, model refused, unexplained sales jumps), then the ranked
"what would help most" list, then the lights on the Measurement page.
