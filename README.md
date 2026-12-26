# TrueMix

**Marketing mix measurement that shows its uncertainty.** TrueMix loads ad-platform and website exports,
cleans them (a person approves every unclear fix), runs four marketing mix models side by side, and turns
the results into one plain answer per channel, a careful budget plan and a plan of which tests to run next.

> **Live demo:** [truemix.streamlit.app](https://truemix.streamlit.app/) · runs on made-up data for a fictional online shop
> (two years, seven campaigns on Google, Meta and TikTok, $4.7M ad spend, a 50% profit margin so break-even is $2 back per $1),
> plus one real brand from a public dataset (no answer key).

> **Watch:** [the 90-second video tour](https://youtu.be/VeMZHXlE0ro).

> **The story behind it:** [the write-up](docs/WRITEUP.md): the problem, the decisions that matter, honest results and lessons.

![A short tour: brand search's return by source, one answer per channel, the budget planner, the test plan and model accuracy](docs/images/truemix-tour.gif)

> **About this project:** a personal project, built independently. It uses only made-up data and public
> datasets, and contains no code, data or methods from any employer.

## Why it exists

Most marketing mix tools hand you one model's numbers. Those numbers can be precise and still wrong. In the
demo, for brand search:

| Source | Back per $1 |
|---|---|
| Google Ads' own report | $3.92 |
| Simple baseline / Robyn method (two models without a lift test) | $0.56 / $0.44 |
| PyMC-Marketing / Google Meridian (two models that learned from a lift test) | $2.96 / $3.61 |
| The lift test itself | $3.44 |
| **The true answer (known only because the data are simulated)** | **$3.00** |

TrueMix shows all of these side by side instead of picking one. It is built around four ideas:

1. **Compare several models instead of trusting one.** A simple regression baseline, the Robyn method
   (reimplemented in Python), PyMC-Marketing and Google Meridian (both Bayesian, both calibrated with a lift
   test) run on the same prepared data. There is no automatic "best model": a good fit doesn't prove the
   returns are right.
2. **Say how sure we are.** Every return-on-spend figure comes with a 90% range. A channel only gets
   "room to grow" or "consider trimming" when *every* model's range sits on the same side of break-even.
   Otherwise the answer is "keep as is" or "don't move money yet", with the test that would settle it.
   On the demo, though, no channel's true next dollar reaches the $2 break-even, so a "trim" call couldn't be
   wrong there: TrueMix flagged 4 of 7 channels and never suggested growing one. Its weak spot is YouTube: the
   models put its next $1 at about $0.79 against a true $1.62. That is still below break-even, so the call holds,
   but at a 65% margin ($1.54 break-even) trimming YouTube would be wrong.
3. **A data pipeline that fixes itself, with approval.** Platform detection, column mapping and quality
   checks run automatically. Only identical duplicate rows are fixed without asking (logged, and it can be
   undone); anything unclear waits for a person. Before any model runs, a readiness check stops the run if
   the data would make the answers wrong (missing sales days, unconverted currencies, half-counted recent days).
4. **Your data stays with you.** The models run on your own PC (one double-click starts TrueMix); the
   dashboard can be shared online as a single results file, opened privately per browser tab.

## One app, three views

A **"View as"** switch at the top of every page shows each kind of user their pages. The numbers are the
same in every view; "Show all pages" brings back the full menu.

![Overview page, executive view](docs/images/overview.png)

| View | Opens on | Sees |
|---|---|---|
| **Executive** (default) | Overview | A one-screen summary: what to do now, what would make us surer, can we trust this; what changed; the budget |
| **Marketer** | What to do | One answer per channel, channel detail, budget planner, tests, Ask TrueMix |
| **Analyst** | Overview, detail open | Every page, including model accuracy, data preparation and every check |

| What to do (marketer) | Channel detail (Search Brand) |
|---|---|
| ![What to do](docs/images/what-to-do.png) | ![Channel detail](docs/images/channel-search-brand.png) |
| **What changed (executive)** | **Budget planner: cut budget** |
| ![What changed](docs/images/what-changed.png) | ![Budget cut](docs/images/budget-cut.png) |
| **Model accuracy (analyst)** | **Experiments and test plan** |
| ![Model accuracy](docs/images/model-accuracy.png) | ![Experiments](docs/images/experiments.png) |
| **Ask TrueMix** | **Run (on your own PC)** |
| ![Ask TrueMix](docs/images/ask.png) | ![Run](docs/images/run.png) |
| **Data preparation** | **Data health** |
| ![Data preparation](docs/images/data-preparation.png) | ![Data health](docs/images/data-health.png) |

- **Overview:** a one-minute summary (do the ads as a whole pay for themselves, what to do now with the dollars
  involved, the test that would settle the most, and whether to trust it all); below it, spend, revenue and the
  revenue split week by week, each as a range across the models.
- **What changed:** why revenue moved against the period before or the same weeks a year earlier, driver by
  driver (each channel, promotions, the baseline, and what no model explains).
- **What to do:** one answer per channel and at most three actions, with "what if we ran this test?"
  estimates. The full analysis sits behind a button for the analytics team.
- **Channel detail:** one channel at a time: its answer and why, spend week by week, where extra money stops
  working ("you are here" on each model's curve), each model's figures, its lift tests next to the models, the
  platform's own claim, and questions about the channel answered in place.
- **Model accuracy:** each model's miss on weeks it never saw, next to a simple guess, and a plain warning that
  a good fit doesn't prove the returns are right.
- **Experiments:** the lift tests on record, which taught a model and which are independent checks, a scorecard
  of each model against the independent ones, and a **test plan for every channel** (holdout, budget test or
  "measure the move"; when, what it costs in sales, what it would settle).
- **Budget planner:** three questions: shift within the same budget (small moves, at most 10% per campaign, that
  every model expects to help), add budget, or cut budget. Your own limits per campaign (for example, a contract
  that can't change). Impact on revenue and profit as a range, never as a promise.
- **Ask TrueMix:** questions in your own words ("did we break even on brand search?", "how much more can I
  spend on Facebook?"). A marketing dictionary maps everyday terms (ROAS, iROAS, adstock, headroom, point of no
  return...) to TrueMix's figures; every answer comes from the saved results and is checked so it contains no
  number that isn't in them. Rule-based, no AI model involved.
- **Run (local only):** a setup check, new export files with a preview of how each was recognised, data issues
  and "was this a promotion?" questions answered with buttons, "Run everything" with live progress, and "Share
  the dashboard" (one .zip file).
- **Data preparation / Data health:** how each export was recognised and mapped, every issue found, the fix
  suggested and who decided (for example, a real Black Friday push kept as is); quality checks, coverage and
  "Ready to model?".
- **Business settings:** profit margin, which sets break-even (a 40% margin means $2.50 back per $1), the
  reporting currency, and the lifetime value of a new customer for six business types.
- **Open a results file:** the dashboard for a client from a file made on the analyst's PC, as a private copy
  only that browser tab sees, deleted on close or after 2 hours unused.

## Data problems it catches

Real exports are messy. TrueMix looks for the problems that quietly bend a marketing mix model's answers:

| Problem | What TrueMix does |
|---|---|
| Duplicates, gaps, negative spend, clicks above impressions, spend spikes | Flags each one with a suggested fix; a person approves or keeps it as is |
| Overlapping or restated exports (the same days pulled twice with different numbers) | The newest pull wins; older rows are set aside and counted |
| Google Ads API cost in micros, several currencies | Divides per column; converts at that day's rate; a missing rate blocks publishing (never guessed) |
| Recent days still filling in | Left out of the models until complete, with the reason shown |
| A sale missing from the promotions file (its sales would be credited to the ads) | Asks "was this a promotion?" about sales jumps with none recorded, weeks no model explains, and recorded sales that didn't lift sales |
| Spend that barely varies, channels that move together, under a year of history | Warns before the models run, and marks those channels' answers as leaning on assumptions |

## How well does it work? (honest status)

Everything accuracy-related is tested against a plan written **before** the run, so results can't be tuned
after the fact. Details in [`docs/benchmarks/`](docs/benchmarks/) and the statistics reviews in
[`docs/stats_reviews/`](docs/stats_reviews/).

| Test | Result |
|---|---|
| Our own demo data (answer key known) | Both Bayesian models met every target fixed in advance. Average return error (dollars back per $1, averaged over the 7 campaigns): PyMC-Marketing $0.19, Google Meridian $0.46, simple baseline $0.74; true value inside the 90% range for 7 of 7 campaigns. PyMC-Marketing's lead depends partly on a curve-shape assumption that resembles how the demo was generated; much of both models' gain comes from the lift test. |
| Next-dollar return (what budget moves depend on) | **Not solved.** No model ranks the campaigns reliably, which is why the planner moves at most 10% and only where all models agree. |
| Budget planner, 23 datasets with known truth (demo + 22 from an independent benchmark) | The careful same-budget plan **never lost money** (median 96% of the best possible gain). The models' own picks for **extra** money and for a **cut** beat an even spread in 22 of 23 datasets but lost once each, so for those the app starts from an even spread and lets you decide. The models predicted 2–13× more gain than really came, so no predicted gain is shown as a promise. |
| Independent synthetic benchmark (Heusch 2026), PyMC-Marketing and Meridian | **Not passed.** Neither beat its own starting assumptions on average return. Both libraries failed in the same way (a lift test fixed one channel and the excess moved to another), which points to the data, not one model's settings. |
| 63 real online brands (Conjura dataset, no answer key) | **Not passed, but encouraging.** Crashes found in the first 24 brands were fixed; then 390 runs on 39 new brands had none. On small brands the models often predicted no better than a simple average. The "Can we trust this?" checks now flag those cases. |

**In short:** the pipeline, the comparison and the planner's safety rules work. The models' accuracy has
not yet been shown on real data. The next steps are a review by an outside MMM practitioner and a real pilot
checked against a new lift test.

## What TrueMix does and doesn't do yet

Compared with what established commercial MMM platforms offer:

| Capability | TrueMix |
|---|---|
| Bayesian MMM calibrated with lift tests | ✅ PyMC-Marketing and Google Meridian, each with one test held back as an independent check |
| Several models compared instead of one | ✅ Four, side by side, with agreement and "how much the data taught it" |
| A range on every figure | ✅ 90% ranges, and advice only where every model is sure |
| Carry-over and diminishing returns per channel | ✅ Response curves, next-dollar return, break-even and saturation points |
| Budget scenarios | ✅ Same budget, add budget, cut budget, with per-campaign locks and limits · ⏳ hit a revenue target, maximise profit, fixed $ per channel |
| Why revenue changed (source of change) | ✅ Driver by driver, as ranges across the models · ⏳ economy and competitors as drivers |
| Which experiment to run next | ✅ A test plan for every channel, scheduled, with its cost in sales |
| Data pipeline with quality checks | ✅ Automatic detection, checks, approval, readiness gate |
| Regional (geo) models | ⏳ Not yet (Meridian supports them; the data contract reserves a column) |
| Baseline that changes over time, multiplicative effects | ⏳ Planned as an experimental model |
| Halo effects (video → brand search → sales), brand health | ⏳ Phase 2 |
| Macroeconomic and competitor data | ⏳ Phase 2, kept only if it improves accuracy on hidden weeks |
| Forecasts and flighting plans | ⏳ Phase 2 |
| TV, print, outdoor and other offline media | ⏳ Not in the data schema yet (8-week carry-over for TV is tested on the benchmark) |
| Other goals (leads, store visits, awareness) | Revenue or orders today · ⏳ leads through CRM data |
| Proven on real clients | ⏳ Not yet: an outside expert review and a pilot come next |

## How it's built

Four modules that only talk through standard tables saved as files (contracts in
[`src/core/schema.py`](src/core/schema.py)), so any piece can be replaced on its own, for example CSV
uploads by API connectors, or a new model:

```
raw exports ─► Data Ops ─► ads_daily, site_daily, promotions, lift tests, quality report
                              │
                              ▼
                         Measurement ─► readiness, model results, response curves, fit, comparison, trust checks
                              │
                              ▼
                    Planning ─► budget plan, test plan        App (Streamlit) ─► reads saved tables only
```

- **Heavy models run on a PC; the website only reads their saved results.** The hosted app installs just
  four libraries (`requirements.txt`); a test makes sure it never loads a modelling library. Google Meridian
  lives in its own environment because its library versions clash with the rest.
- Python 3.12 · pandas · Streamlit · Plotly · PyMC-Marketing 1.5 · Google Meridian 2.3 · 320 automated tests
  (pytest), including checks that the pages never contradict each other and use the same models.

## Run it yourself

```powershell
git clone <this repository>
cd truemix
python -m venv .venv
.venv\Scripts\Activate.ps1                      # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt             # add -r requirements-models.txt to run PyMC-Marketing
python -m src.local                             # or double-click TrueMix.bat on Windows: opens with the Run page
```

`streamlit run app.py` also works, without the Run page. Google Meridian needs its own environment
(`requirements-meridian.txt`, see the comments in that file).

Useful commands (the client name defaults to the demo):

| Command | What it does |
|---|---|
| `python -m src.refresh` | One-button refresh: fixes, data, readiness, models, checks, advice, budget plan, test plan |
| `python -m src.data_ops.pipeline` | Load the exports, check them, ask about new issues, publish clean data |
| `python -m src.measurement.compare` | Compare all models (agreement, pays back, vs the answer key on the demo) |
| `python -m src.planning.optimizer` | Budget plan within the limits (`--extra=0.05` adds budget, `--extra=-0.05` cuts) |
| `python -m src.planning.test_planner` | Which test to run on each channel, and when |
| `python -m pytest` | Run the tests |

## Data and credits

- **License:** the code is under the [MIT License](LICENSE). The included Conjura brand data stays under its own
  CC BY 4.0 license (credit below).
- **Demo data:** generated by [`src/generate_data.py`](src/generate_data.py), with platform-style column names,
  promotions, planted data errors, two lift tests and an answer key (`clients/demo_ecommerce/data/_truth/`).
  Its realism (budgets that move together, promotions, paused campaigns) is modelled on the Conjura dataset.
- **Conjura MMM dataset:** Anderson (2024), figshare, DOI 10.6084/m9.figshare.25314841.v3, CC BY 4.0. One
  anonymised brand from it is included as the second client (`clients/real_brand_conjura`, chosen by a rule
  written before any run); the rest was used for robustness tests only.
- **Heusch (2026),** *A Synthetic Benchmark Dataset with Endogenous Marketing Spend for Validating MMMs*, CC BY 4.0,
  used as an independent benchmark (not included here).
- Built on [PyMC-Marketing](https://github.com/pymc-labs/pymc-marketing) and
  [Google Meridian](https://github.com/google/meridian); the second model follows the method of Meta's
  [Robyn](https://github.com/facebookexperimental/Robyn).

## Roadmap

An outside expert review · an experimental model with a baseline that changes over time · "hit a revenue
target" planning · an onboarding report for new data · campaign grouping · a marketing calendar import ·
advice based on customer lifetime value (subscription, lending, cards, insurance) · a real pilot.
