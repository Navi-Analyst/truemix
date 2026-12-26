# TrueMix: a marketing-measurement tool that says how sure it is

*A portfolio project, built November–December 2026. Live demo: [truemix.streamlit.app](https://truemix.streamlit.app/) · 90-second video: [youtu.be/VeMZHXlE0ro](https://youtu.be/VeMZHXlE0ro) ·
code: this repository.*

## In one paragraph

Marketing teams decide where millions of dollars go based on numbers that are often confidently wrong. Ad
platforms grade their own homework, and a single marketing mix model (MMM) can fit the past beautifully while
getting the return per channel badly wrong. I built TrueMix to do what I wanted as an analytics leader: run
**four MMMs side by side**, show **how sure** each answer is, check them against **lift tests**, and turn all of
it into **one plain answer per channel** that a channel manager can act on, without ever moving money where the
evidence is weak. It ships as a web app with three views (marketer, executive, analyst), a data pipeline that
asks before it guesses, a careful budget planner, a test planner, and an honest scorecard of what has and hasn't
been proven.

## The problem

Three things make marketing measurement hard, and most tools hide at least one of them:

1. **Platforms over-claim.** Google, Meta and TikTok count every sale their ads touched, including people who
   would have bought anyway. In the demo, Meta reports $4.05 back per $1 on retargeting; the true figure is $2.50.
2. **A good fit doesn't mean the right answer.** On the demo, every model in TrueMix predicts hidden weeks of revenue
   within about 2% (a simple guess misses by 14%). Yet on brand search they disagree by a factor of eight.
3. **Budget moves depend on the next dollar, not the average one.** A channel can return $3 per $1 on average
   and still waste the next dollar because it's saturated. In the demo, brand search and retargeting have the
   best average returns ($3.00 and $2.50) but are among the worst places for the next dollar ($0.94 and
   $0.72), while YouTube, second-lowest on average ($1.20), has the best next dollar ($1.62).

## What I built

| For | What TrueMix does |
|---|---|
| The channel manager | One answer per channel ("room to grow", "keep as is", "consider trimming", "don't move money yet"), at most three actions, and plain-English answers to questions like "did we break even on Facebook?" |
| The executive | One screen: do the ads as a whole pay for themselves, what to do now and the dollars involved, the test that would settle the most, whether to trust it all, and why revenue changed since last period, driver by driver |
| The analytics team | Four models compared on the same data, their ranges, a check of each against lift tests, model accuracy against a simple guess, a readiness check before any model runs, and every data issue with who decided what |
| The budget owner | Small, safe shifts within the same total, or where to add or cut money; your own limits per campaign; the impact on revenue and profit as a range, never a promise |
| The experimentation lead | Which test to run on each channel, when, what it costs in sales, and what it would settle |

The four models are a simple regression baseline, the Robyn method (Meta's approach, reimplemented in Python),
PyMC-Marketing and Google Meridian. The last two are Bayesian and learn from a lift test. A "View as" switch
shows each kind of user their own pages; the numbers are the same in every view.

## The decisions that matter

**No "best model".** The tempting design is to pick the model with the best fit. I chose not to, because fit
doesn't identify returns: two versions of the same model with a 3× difference in brand search's return had
identical accuracy on hidden weeks. TrueMix shows every model, says where they agree, and treats disagreement
as information.

**"Agree" is not "right".** Early on, the two simplest models agreed that brand search returned about $0.50
per $1. The truth was $3.00. That finding shaped the whole product: agreement only counts as strong evidence
when the ranges are narrow, and the app labels weak evidence as weak.

**Advice only when every model is sure.** A channel gets "room to grow" or "consider trimming" only when every
model's 90% range for the *next* dollar sits on the same side of break-even. Otherwise the answer is "keep as
is" or "don't move money yet", together with the test that would settle it. On the demo, no channel's true next
dollar reaches the $2 break-even, so a "trim" call couldn't be wrong there: TrueMix flagged 4 of 7 channels and never
suggested growing one. Its weak spot is YouTube: the models put its next $1 at about $0.79 against a true $1.62.
That is still below break-even, so the call holds, but at a 65% margin ($1.54 break-even) trimming YouTube would be
wrong.

**Lift tests as the referee, with one kept back.** The Bayesian models learn from one lift test; the other is
kept as an independent check that no model has seen. Holdout tests are compared with what each model says going
dark would lose, so the comparison is like for like.

**A careful planner, chosen by a rule written before the test.** My first planner allowed ±30% moves and lost
money on the demo, because every model wrongly cut YouTube, which truly had the best next dollar. The version
that shipped moves at most 10% per campaign, and only where every model expects a gain. I wrote the pass rule
before running it on 23 datasets with known answers: it **never lost money** and captured a median **96%** of
the best possible gain. The models promised 2–13× more gain than really arrived, so the app never shows a
predicted gain as a promise. I graded "add budget" and "cut budget" the same way. The models' own picks beat
an even spread in 22 of 23 datasets each, but each lost once; for the cut, on the demo itself, because every
model again cut YouTube. So for those two questions the app starts from an even spread and lets the person
decide, and says why.

**Self-healing data, with a human in the loop.** Platform exports are detected and mapped automatically, and
quality checks run every time. Only clear errors (identical duplicate rows) are fixed without asking, logged
and reversible. Everything else waits for a person: the demo's Black Friday spike is real, and the right
answer is to keep it.

**Ask, don't guess.** A sale missing from the promotions file is one of the biggest risks in e-commerce
measurement: the models hand its extra sales to the ads. TrueMix never decides on its own that a sales jump was a
promotion (that would take credit from ads that worked). It asks: "sales were 34% above the usual level in the
week of 14 November, with no promotion recorded and ad spend up only 9%: was there a sale?" The same goes for
weeks no model explains and recorded sales that didn't lift sales. Before any model runs, a readiness check
stops the run if the data would make the answers wrong (missing sales days, a currency without an exchange rate,
recent days still filling in), and warns when they would only be less certain.

**Built to stay private.** The heavy models run on the analyst's own PC (one double-click); the online app only
reads saved results, and a client's dashboard travels as a single results file that opens privately in one
browser tab.

## Results, honestly

I froze every accuracy target **before** running the models, so results couldn't be tuned after the fact.

**On the demo** (simulated data, so the true answers are known):

| | Average return error vs truth ($ back per $1, averaged over 7 campaigns) | Truth inside the 90% range |
|---|---|---|
| Simple baseline | 0.74 | 3 of 7 campaigns |
| Robyn method | 1.00 | 5 of 7 |
| PyMC-Marketing | **0.19** | 7 of 7 |
| Google Meridian | 0.46 | 7 of 7 |

The Bayesian models' gain comes mostly from the lift test. PyMC-Marketing's lead also depends partly on a
curve-shape assumption that resembles how I generated the data. I report that rather than let the number speak
for itself.

**Brand search, the hardest case:** Google Ads reports $3.92; the two models without the lift test say
$0.44–$0.56; the two with it say $2.96–$3.61; the test measured $3.44; the truth is $3.00.

**Outside the demo, it hasn't passed yet.** On an independent synthetic benchmark (Heusch 2026), neither
Bayesian model beat its own starting assumptions. Both failed in the same way, which points to the data, not
to one model's settings. On 63 real online brands (the Conjura dataset, no answer key), crashes found
in the first 24 were fixed, then 390 runs on 39 new brands had none.
But on smaller brands the models often predicted no better than a simple average. TrueMix's "Can we trust this?" checks now flag those cases instead of hiding them. One of those
real brands is in the live demo as a second client: there the models clearly disagree (the two simpler ones put
the main channels at $4.70–$12 back per $1, PyMC-Marketing at about $1.10, and Meridian refuses to give an answer
because its checks fail), so the advice for those channels is "don't move money yet", which is the honest answer.

**Next-dollar returns, what budget moves really depend on, are not solved** by any model. That is why the
planner is cautious and the advice says "keep as is" so often.

## What I learned

1. **Fit is cheap; identification is hard.** Every model fits the past. Very few data sets contain enough
   independent variation in spend to tell channels apart, and the honest output is often a wide range.
2. **Experiments beat modelling.** A single four-week lift test moved brand search from about $1 to about $3
   per $1, more than any modelling choice did. That's why TrueMix plans the next test for every channel.
3. **Coverage can flatter you.** Wide enough ranges contain the truth even before seeing any data: the
   starting assumptions alone covered 7 of 7 campaigns. What showed real learning was the error falling from
   0.80 (assumptions only) to 0.19.
4. **Models overpromise.** The careful planner's real gains were 2–13× smaller than the models predicted, so
   impact is shown as a range with a warning.
5. **"Usually better" isn't good enough when someone acts on it.** The models' budget cut beat an even cut in 22
   of 23 datasets and still lost money on the one I know best. A tool people act on needs the cautious default,
   with the cleverer option behind a person's decision.
6. **Write the pass mark first.** Pre-registering targets and rules stopped me from grading my own homework,
   and turned two disappointing benchmarks into findings instead of things to tune away.

## How I built it

I designed the product, made every modelling and product decision, and validated the results. The code was
written with an AI coding assistant (Claude Code), working in small steps that I reviewed. To avoid trusting
one AI's judgement, I added four layers of checking: a simulated shop with a known answer key, three AI
reviewers with separate briefs (statistics, data engineering, marketing leadership), an independent benchmark
built by someone else, and 320 automated tests, including business rules I stated in plain English (for
example, "a budget move must never contradict the channel's advice without saying why"). The next layer is a
review by a human MMM practitioner.

## What's next

A review by an outside MMM practitioner · an experimental model whose baseline can change over time
(promotions and seasons that scale sales rather than add to them) · "what would it take to hit this revenue
target?" planning · customer lifetime value feeding the advice (subscriptions, lending, cards, insurance;
the calculator is built, the advice still uses the profit margin) · regional models and halo effects (video
lifting brand search) · a real pilot, judged against a new lift test.
