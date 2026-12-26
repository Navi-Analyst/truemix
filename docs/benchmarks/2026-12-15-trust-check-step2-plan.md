# "Can we trust this?" check, step 2 (after the models): rules and limits (written before running it on any data, 2026-12-15)

**Why:** step 1 (data only) catches data problems but does not tell which larger channels the models learn little about
(`2026-12-15-trust-check-results.md`). Step 2 looks at what the models actually produced. It reads only saved results from the current data
(the same results `compare` uses) and adds rows to the same `trust_check` table, marked `stage = after_models`. A channel's final light is the
worst of its step 1 and step 2 checks.

## Channel checks
| Check | Measures | Amber | Red |
|---|---|---|---|
| Data taught little | Model 3's range width / its assumption's range width (`posterior_to_prior_width`) | 0.7 or more ("mostly assumption") | 0.9 or more |
| Models disagree | `compare`'s next-dollar agreement label | "partly" | "disagree" |
| Wide ranges | `compare`'s evidence label | "weak" | - |

## Business checks
| Check | Measures | Amber | Red |
|---|---|---|---|
| Models missing | Model 1, Model 2 or Model 3 has no result for the current data (refused or not run) | any missing | - |
| Better than a simple average | median of the models' hidden-weeks error vs repeating the average of the 13 weeks before | not lower | - |
| Unexplained sales weeks | training weeks where **every** model misses in the same direction by more than 15% and more than 4x its own typical weekly miss | 1 or 2 weeks | 3 or more |

Unexplained weeks are listed by date and direction ("sales 30% above what the models expect"). They usually mean something is missing
(a sale, a stock-out, a launch, a tracking problem) and feed the "what would help most" list (step 3).

## How we'll judge it (expectations written now)
1. **Heusch (has an answer key):** channels that step 2 marks amber or red have a larger average-ROI error (% of truth, median over the
   models) than green channels. This is the real test: do the lights point at wrong answers?
2. **Real brands (no answer key):** amber or red channels are less stable (estimate moves more than 1.5x when 26 weeks are removed) than green.
3. **Heusch versions with the faulty promotion calendar** have more unexplained sales weeks than the same versions with perfect promotions.
4. **The demo:** reported as it comes out.

Benchmark folders keep Model 3 runs that failed the convergence rules (marked in `status.json`); they are left out here, as the app would
never have them. No limit is changed to make these come out better; a change needs a written reason in this file.

## Change after the first run (2026-12-15, owner approved): what red means
**Red now means "don't move money on this until it's resolved"**, and is kept for: the models clearly disagree (ranges don't overlap),
spend too steady to measure (step 1), two channels moving in step (step 1), and under a year of history (step 1).
Removed red levels (they become amber): data taught little (0.9 or more), sales noise (over 20%, step 1), 3 or more unexplained weeks.
Reason: on the first run half of all real channels were red, which would teach users to ignore warnings; and "data taught little"
answers were not further from the truth on Heusch (median error 79% vs 152%) and were *more* stable on real brands, so red overstated them.
The amber limits are unchanged. Before and after numbers are in the results.

## Top-3 "what would help most" (2026-12-15, owner approved)
Every warning stays in the full table; the user first sees at most three actions. Each candidate gets a score, and the three highest
(one per kind of action) are shown. Scores rank by (1) how strongly our tests show the action changes the answer, and (2) how much spend it affects.
| Action | When | Score |
|---|---|---|
| Upload a promotions calendar | no promotions file | 0.95 |
| Check the weeks no model explains (listed by date) | any unexplained week | 0.90 (in Heusch, a faulty calendar meant 6.4 such weeks vs 1.1) |
| Run a lift test on one channel | the biggest channel (by spend) with models disagreeing, data that taught little, or weak evidence | 0.50 + its spend share, +0.30 if the models clearly disagree (capped at 0.99) |
| Group or separate two channels that move in step | red "moves with another channel" | 0.50 + the pair's share |
| Run a budget test (raise or cut about 30% for 4-6 weeks) | steady spend (amber or red) on a channel with at least 10% of spend | 0.40 + its share |
| Check that the promotions file is complete | spend jumps in sale weeks on a channel with at least 10% of spend | 0.35 |
| Add more history | under 78 weeks | 0.30 |
These scores are judgement, not measured; how much each action would change a client's answer is planned as a "what if" estimate (step 4).
