# "Can we trust this?" check, step 2 (after the models): results (2026-12-15)

Plan (committed before running it on any data): `2026-12-15-trust-check-step2-plan.md`. Data: `2026-12-15-trust-check-step2-results.csv`.
Run on 178 datasets: 52 Heusch versions and 63 real brands (full history and with 26 weeks removed). Model 3 runs that failed the
convergence rules were left out, as the app would never have them. No limit was changed after seeing results.

**Verdict: the lights point the right way where there is an answer key, and unexplained weeks catch a faulty promotion calendar.
But "green" does not mean "right", stability does not show trust, and there are too many reds to be useful as they stand.**

| Expectation | Result |
|---|---|
| 1. Heusch: amber/red channels have larger ROI errors than green | **Met:** median error 123% of truth (green, 21 channels), 172% (amber), 210% (red). Even green answers are far off |
| 2. Real brands: amber/red channels less stable than green | **Not met:** share of estimates moving more than 1.5x: green 31%, amber 37%, red 24% |
| 3. Heusch faulty calendar: more unexplained weeks than perfect promotions | **Met:** 6.4 weeks on average vs 1.1 (correct price data: 0.6) |
| 4. Demo | Business all green; all 7 channels amber (models partly disagree, weak evidence, steady spend from step 1) |

## Reading it
- **Unexplained weeks work:** they jump when promotions are missing from the data and fall when they are complete. 82-83% of real brands
  have at least one (2-5 on average), which is where the "what would help most" list should start.
- **"Models disagree" and "wide ranges" point at both wrong and unstable answers**, modestly (Heusch error 172% vs 147%; real brands moving 30% vs 23%).
- **"Data taught little" behaves differently from what we assumed:** where Model 3 mostly repeats its assumption, the answer is *more*
  stable (an assumption doesn't move when data are removed) and, on Heusch, sometimes closer to the truth, because the assumption happened to
  be sensible. It is still the honest warning ("this is mostly our assumption"), but it is not a sign of a wrong answer, and red for it
  overstates the problem.
- **Too many reds:** half of all real channels are red and only 9% green (Heusch: 56% red, 13% green). A user who sees red everywhere stops reading.
  "Models missing" is amber for most benchmark folders because Model 2 or Model 3 refused.
- Being stable is not the same as being right: an answer can repeat the same assumption every time.

## Next (step 3, needs the owner's decisions)
- What red should mean (e.g. only "models disagree" with no overlap, or a missing target), so it stays rare and actionable.
- A short ranked summary instead of every warning: the 2-3 things that would help most, starting with unexplained weeks and lift tests on the
  biggest uncertain channels.
- Any change to these limits needs a written reason in the step 2 plan.

## Bug found and fixed
The data fingerprint (`data_version`, e.g. "a3f9c210") was read back as a number when it contained only digits (about 1 in 40), so good results
were hidden as "from older data". Tables now read it as text (`core/tables.py`, test added). Earlier benchmark scores did not use this check.

## After the owner's changes (2026-12-15): red redefined, top-3 list added
**Red** now means "don't move money on this until it's resolved" (reason in the plan). Real channels red: 50% before, 27% after
(amber 64%, green 9%). Heusch: 53% red (its models disagree a lot). On Heusch, red now singles out the worst answers more clearly:
median error 222% of truth (red) vs 126% (amber) and 123% (green). Real-brand stability still doesn't separate the lights (29-30% move either way).

**Top-3 "what would help most"** (`trust_actions`; rules in the plan): across 115 brands and versions, a lift test on the most uncertain
big channel is ranked first for 97 of them, the weeks no model explains appear in the top 3 for 91, and "check the promotions file is complete"
for 22. Demo: (1) a lift test on Prospecting_Broad, (2) a budget test on the same channel.
