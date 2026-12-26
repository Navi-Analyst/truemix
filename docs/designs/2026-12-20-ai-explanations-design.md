# AI explanations: design (roadmap step 7), 2026-12-20

**Owner's decision (2026-12-20): option A, templates only, for now.** Option B (Claude) can be added later as a second
writer on the same facts sheets; nothing built for A is thrown away. Free questions (5) wait for B.

## What it is for
The channel manager reads one answer per channel ("Consider trimming up to 10%") and wants to know **why**, in their
own words, without opening "Show the analysis". The analytics team wants quick answers to "why do the models
disagree?" and "what changed since the last refresh?". Today every page explains itself with fixed sentences; this
step adds answers to the questions people actually ask.

## What it answers (MVP)
1. **Why this advice?** "Why does Search Brand say trim?" (per channel; button on What to do and Channel detail)
2. **Why do the models disagree?** e.g. Search Brand $0.44 to $2.96 per $1, and what would settle it (the lift test)
3. **What changed since the last refresh?** New data, advice that moved, models re-run (from `refresh_log` and the
   previous results)
4. **Can I trust this?** The checks behind the traffic light, in plain words
5. **Free question** about the saved results (AI Copilot page), e.g. "where would an extra $5K a month do most good?"

## How it works: two layers
1. **Facts (plain Python, no AI, fully tested).** For a question, TrueMix gathers the relevant numbers from the saved
   tables only (`channel_advice`, `model_results`, `trust_check`, `trust_actions`, `lift_tests`, `budget_plan`,
   `test_plan`, `refresh_log`...) into a short "facts sheet": every number already rounded and labelled.
2. **Writer.** Turns the facts sheet into a short answer for the reader (channel manager or analyst).

## Rules it must follow (each one becomes an automatic test)
- **Uses only the facts sheet.** It never invents a number: every number in an answer must appear in the facts
  sheet, or the answer is replaced by the plain facts.
- **Never contradicts the advice** on What to do or the budget planner, and never picks a "best model".
- **Always says how sure we are** (ranges, "the models disagree", "no lift test yet"), never "the ROI is X".
- **Says what would settle it** (the test plan) when the answer is uncertain.
- No "ROI", "Model 2", "posterior" on channel-manager answers (the same wording rules as the pages).
- Read-only: it can suggest, never change data, settings or budgets.

## The decision for the owner: which writer?
| Option | What it means | Cost | Privacy | Quality |
|---|---|---|---|---|
| **A. Templates only** | Pre-written sentences filled with the facts | Free | Nothing leaves the PC | Correct but stiff; no free questions (5) |
| **B. Claude (Anthropic's API)** | The facts sheet is sent to Claude, which writes the answer | About 3 US cents per answer with the most capable model (a facts sheet is ~4,000 words' worth of tokens); about 0.1 cent with the smallest one | Only the facts sheet leaves the PC (aggregated results, never raw exports, no personal data); needs your own API account and key, kept in secrets | Natural, answers free questions |
| **C. Both (recommended)** | Templates always work (offline, online demo, no key); Claude is an optional switch on top | Free by default; a few dollars a month in real use | As A unless switched on | Never worse than A |

**Online demo (all options):** the answers for the sample shop's standard questions are written in advance on your PC
and saved, so the online app costs nothing, needs no API key and can't be misused. Free questions (5) work only in
local mode, with the switch on.

Note: "data stays private" is one of TrueMix's selling points, so with option B or C the app says plainly, before the
first question, what is sent and to whom.

## Build order (about 3 sessions)
1. Facts sheets for questions 1-4 + template answers + the rule tests (works with no AI at all).
2. "Explain" buttons on What to do and Channel detail; answers saved for the online demo.
3. (Option C) the Claude switch, the number check, the AI Copilot page with free questions (local mode).
A marketer review of the answers' wording after step 2.

## Not in the MVP
Fix suggestions from the AI (Data Ops already suggests fixes by rules), voice, emailing summaries, a PDF for executives.
