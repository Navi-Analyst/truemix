# Budget planner: "we have to cut X%, where?" — plan and pass mark

Written 2026-12-23, **before this mode was built or run** (owner's request, after the marketing review's #6 "Spend less" mode and a look at an established MMM tool's "Budget cut" objective).

## What the mode does
The total budget falls by a chosen share (default 5%; the page allows 1–20%). Only cuts: no campaign gets more.
- Each campaign can fall at most **its own largest-decrease setting if the user gave one, else the larger of the general limit (10%) and twice the cut** (a 10% cut with one channel locked can't be found inside ±10% per channel). Never below a floor the client set. Campaigns marked "Don't move money yet" and campaigns the user locked keep today's budget.
- **Even cut:** every movable campaign cut by the same share (in proportion to today's budgets), within its limits; money a capped campaign can't give comes from the others. What a manager would do without a model.
- **Suggested cut (consensus):** start from the even cut, then move slices between campaigns while **every** model expects a higher result (maximise the most pessimistic model's result, as in the careful planner and the "Add budget" grading).
- The user can also type their own cut; the page shows each model's expected impact for every option.

## Grading (true curves, same datasets as the careful planner and "Add budget")
Demo (revenue, 7 campaigns; true curves from truth.json; "Don't move money yet" locks on) and the 22 Heusch datasets (only models that passed their checks vote; no locks), default limits. Two cuts: **5% and 10%**.

**Pass mark:** the suggested cut loses, under the truth, **no more revenue than the even cut, in every dataset, at both 5% and 10%** (a difference under $1 a day counts as equal).

Also reported: true revenue lost per $1 cut for the suggested cut, the even cut and the best possible cut (truth known, same limits); the models' predicted loss vs the truth; how much money the suggestion moved away from the even cut.

## What the page does
- **If it passes:** the page starts from the suggested cut (editable) and shows the even cut next to it.
- **If it doesn't:** like "Add budget", the page starts from the even cut, lets the user type their own, shows the models' impact range for both, and says the models couldn't reliably pick where to cut. It does not suggest its own cut.
Either way the impact is shown as the range across the models with "real changes were smaller than the models expected", and the channels What to do says to trim are named as the natural first place to look (that advice was graded separately).
