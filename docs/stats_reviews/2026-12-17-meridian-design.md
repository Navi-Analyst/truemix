# Statistics review: 2026-12-17 (meridian-design)

Design review of Model 4 (Google Meridian), written before any project code exists. Started 2026-12-17, finished 2026-12-18.

## Summary (for the owner)
Meridian can be built in about a week as a fair fourth opinion. There is one practical blocker and one real design choice.

**The blocker.** Meridian cannot be installed in the project's `.venv`. The current version (2.3.0) requires older pandas, numpy and ArviZ than the ones TrueMix and PyMC-Marketing use: pandas below 3 (we pin 3.1.1), numpy below 2.4 (we pin 2.5.5) and ArviZ below 0.20 (PyMC brings 1.3.0). It does install and run on your Windows PC in a **separate environment**. I tested this in a throwaway folder: a full run on the demo took about 1 to 1.5 minutes and about 1 GB of memory, so Colab isn't needed. Model 4 will therefore run in its own environment and hand its results back through files, which fits the module rules anyway.

**The design choice.** Meridian's own default curve is fixed at "always diminishing returns" (no S-shapes). Model 3 got much of its demo gain from our channel-type shape rule, and that rule resembles how our generator was built. I recommend that Meridian **keep its own default shape**, so it is a genuinely different second opinion. Expect it to miss YouTube's next-dollar return as a result: no diminishing-returns curve can say the next dollar earns more than the average dollar. In my test, Meridian also could not run with a free shape at all. Every draw failed, so that option isn't even available without debugging.

**What my test runs showed** (scratch copy, Meridian's own ROI calculations, so only a preview):
- **Calibrated on LT-001:** average-ROI error 0.46–0.48. That's worse than Model 3 (0.19), better than Model 1 (0.74) and better than its priors alone (0.59–0.64). The truth was inside the range for 7 of 7 campaigns.
- **Without the lift test:** average-ROI error 0.69–0.70.
- **Hidden-weeks error:** 1.6%, the same as Model 3.
- **Convergence:** every run had **1–6 divergences out of 4,000 draws**. Under our frozen "0 divergences" rule, all of them would be refused. That is the biggest risk to the one-week plan.

**What's done well.** The contracts, the shared weekly inputs, the "(prior only)" row, the uncalibrated twin and the frozen-before-results discipline transfer to Meridian almost unchanged.

**How I measured.** I downloaded the `google-meridian` 2.3.0 wheel (a ready-to-install package file) and read its source. I installed it with TensorFlow 2.21 and JAX 0.12.1 into a throwaway virtual environment in the session scratch folder, not in `.venv`. I exported the demo's weekly inputs (`prepare.to_weekly(build_inputs(...))`) from a **scratch copy** of `clients/demo_ecommerce`, with `CLIENTS_DIR` pointed at the copy.

The test model was a national weekly model with:
- 104 weeks × 7 campaigns, with spend as the media input;
- `knots=1`, plus our 9 controls;
- promotions as a non-media treatment;
- `max_lag=3`;
- ROI prior LogNormal(0.2, 0.9);
- the last 13 weeks hidden through `HoldoutSpec`;
- seed 20261217.

I scored it against `truth.json` with Meridian's own `Analyzer.roi` (training weeks) and `Analyzer.marginal_roi` (+10%, last 13 weeks). Those are **not** the project's planned calculations (see decision 6), so read every number here as a preview, not a result. No project file was changed apart from this report.

### Test-run numbers (demo, revenue; Meridian 2.3.0; 4 chains × 1,000 kept draws after 1,000 adaptation + 500 burn-in unless noted)
| Run | Divergences | R-hat max / ESS min | Time / memory | Avg-ROI error (inside) | Next-$ error (inside) | Search_Brand avg ROI (truth 3.0) | Hidden 13 wks |
|---|---|---|---|---|---|---|---|
| Quick (2 × 200, not for results) | 0 | 1.020 / 99 | 22 s / 960 MB | – | – | – | – |
| Calibrated, Meridian decay prior Uniform(0,1), accept 0.9 | **5** | 1.000 / 1,538 | 51 s / 963 MB | 0.48 (7 of 7) | 0.51 (6 of 7) | 3.88 (2.96–5.87) | 1.56% |
| same, accept 0.95 | **1** | 1.000 / 1,573 | 90 s / 959 MB | 0.48 (7 of 7) | 0.52 (6 of 7) | 3.87 (2.92–5.97) | 1.57% |
| Uncalibrated, Uniform decay | **3** | 1.000 / 1,611 | 38 s / 977 MB | 0.69 (7 of 7) | 0.57 (6 of 7) | 1.00 (0.27–3.12) | 1.58% |
| Calibrated, decay Beta(1,3) (Model 3's prior) | **4** | 1.000 / 1,357 | 91 s / 1,003 MB | **0.46** (7 of 7) | 0.51 (6 of 7) | **3.59** (2.84–5.05) | 1.56% |
| Uncalibrated, decay Beta(1,3) | **6** | 1.000 / 1,056 | 68 s / 1,019 MB | 0.70 (6 of 7) | 0.59 (6 of 7) | 0.94 (0.25–2.90) | 1.55% |
| Calibrated, channel-type shape rule (free slope) | **4,000 of 4,000** | R-hat inf / ESS 4 | – | sampler never moved (0.9 and 0.95) | – | – | – |
| Priors alone | – | – | – | 0.59–0.64 (6–7 of 7) | 0.67–0.69 (7 of 7) | – | – |

For comparison:
- Model 3: average-ROI error 0.19 calibrated / 0.51 uncalibrated; next-dollar error 0.41; hidden weeks 1.6%.
- Model 1: average-ROI error 0.74; next-dollar error 0.37.

In every Meridian run, YouTube's next-dollar ROI was about 0.57 against a true 1.62. Retargeting came out at 2.9–3.3 against a true 2.5, the same over-credit as Model 3, so LT-002 should flag it again.

## Facts confirmed from the 2.3.0 source (no need to re-verify; marked lines below still need checking)
- `ModelSpec` defaults:
  - `max_lag=8`: lags 0–8, so **9** weekly weights;
  - `knots=None`, which means **1** for a national model, i.e. a constant baseline;
  - `media_prior_type='roi'`;
  - `adstock_decay_spec='geometric'`, `saturation_spec='hill'`;
  - `allows_negative_aggregate_baseline=True`.
- Carry-over weights are always normalised (`adstock_hill.py`, `normalize=True`), like Model 3.
- Prior defaults:
  - `roi_m` LogNormal(0.2, 0.9);
  - `alpha_m` (decay) Uniform(0, 1);
  - `ec_m` (half-point, in units of the channel's median non-zero media) TruncatedNormal(0.8, 0.8, 0.1, 10);
  - **`slope_m` Deterministic(1.0)**: a fixed concave Hill curve;
  - `gamma_c` (controls) Normal(0, 5);
  - noise `sigma` HalfNormal(5);
  - `contribution_n` (non-media treatments) TruncatedNormal(0, 0.1, −1, 1);
  - `mroi_m` LogNormal(0, 0.5).
- **Calibration:** `ModelSpec.roi_calibration = CalibrationSpec([ChannelCalibrationSpec([channel], [DateRange(start, end)])])` makes a channel's `roi_m` prior mean the ROI of **media run inside that window**. That is the outcome difference between "media as it was" and "media set to zero only inside the window", divided by the spend in the window. `DateRange` bounds are **inclusive and must be exact time coordinates** (week-start Mondays). The test's end date (Sunday 2026-03-29) would be rejected; the end must be 2026-03-23.
- **`media_prior_type` is one setting for all channels.** So a budget-change test, which would need an mROI prior, can't be entered for one channel while the others keep ROI priors.
- **Holdout:** `HoldoutSpec([DateRange(...)])` hides only the KPI (the target column, revenue here); media in the hidden weeks still feed carry-over, as in Model 3. The `roi_m` prior refers to all weeks, including the hidden ones. **The KPI scaling (mean and standard deviation) uses all weeks, including the hidden ones** (`context.py`: `KpiTransformer(self.kpi, ...)`). This is a small leak; see decision 7.
- **Sampler:** TFP windowed adaptive NUTS (NUTS is the standard Bayesian sampler) with `n_chains`, `n_adapt`, `n_burnin`, `n_keep`, `seed`, `max_tree_depth` (10), `max_energy_diff` (500) and `dual_averaging_kwargs` (default target acceptance 0.85). On the JAX backend (the default in 2.3.0), `dual_averaging_kwargs` **must be hashable**: a plain dict crashes, an `immutabledict` works. The saved sample statistics are only `diverging`, `lp`, `n_steps` and `step_size`. There is **no energy statistic, so BFMI can't be computed**, and maximum-tree-depth hits have to be inferred from `n_steps` ≥ 1,023.
- **Revenue vs other targets:** `kpi_type="revenue"`. For a non-revenue target without `revenue_per_kpi`, Meridian **ignores** the ROI prior and sets its own prior on total media contribution.
- **Data types:** prior distributions must be float64 and built from `meridian.backend.tfd`. TensorFlow Probability's own distributions crash on the JAX backend.
- **Dependencies:** `numpy<2.4`, `pandas<3`, `arviz<0.20`, `tensorflow 2.21`, `tf-keras 2.21`, `jax<1`, and the pinned **nightly** build `tfp-nightly==0.26.0.dev20260130`. TensorFlow 2.21 has a Windows CPU wheel for Python 3.12 (351 MB).

## Decisions
Each decision gives the recommendation, the alternative, whether the owner has to make the call, and the reason.

**1. File and model name**
- **Recommendation:**
  - project file `src/measurement/meridian_mmm.py`, `MODEL = "meridian_mmm"`, twin `meridian_mmm_uncalibrated`, on-screen name "Google Meridian";
  - a small **stand-alone fitting script**, `src/measurement/meridian_fit.py`, that runs inside the separate environment. It reads a prepared-input file and writes the posterior (`clients/<client>/models/meridian_mmm_<target>.nc`, git-ignored) plus Meridian's own summary numbers.
  - The project file does everything else in the main `.venv`: it exports the inputs, then reads the posterior and computes every contract table with the shared code (decision 6).
- **Alternative:** run everything inside the Meridian environment. Project code would then run on pandas 2 and couldn't use the tested shared helpers.
- **Owner's call:** no.
- **Reason:** the version conflict is real. Hand-off by file is the project's own rule, and it keeps the derived numbers on the same code path as Model 3.

**2. Media input: spend, not impressions**
- **Recommendation:** give Meridian **spend** as both `media` and `media_spend`, so curves, ROI and next-dollar ROI are all in dollars, like Models 1–3.
- **Alternative:** impressions as the media input with spend for ROI. This is Meridian's usual set-up; the library converts with a constant cost per impression.
- **Owner's call:** no.
- **Reason:**
  - It keeps the four models comparable.
  - **Search impressions are caused by demand.** People's searches create them, so they would carry demand into the "ad" variable. That is the same rule that keeps sessions out of the drivers.
  - Impressions aren't comparable across platforms.
  - Warning: on the demo, spend also mirrors the generator, which computes effects from spend and adds 8% noise to impressions. That is equally true of Models 1–3, so it doesn't favour Meridian.

**3. Baseline and seasonality**
- **Recommendation:** `knots=1` (Meridian's national default: a constant baseline) **plus our own controls**, exactly as Model 3 has them: trend, 3 yearly Fourier pairs (smooth seasonal waves), holiday shares and one-off events. Use no automatic knot selection, and set `allows_negative_aggregate_baseline=False`, so the total baseline stays positive like Model 3's.
- **Alternative:** Meridian's time-varying baseline (several knots, or automatic selection) instead of the Fourier terms.
- **Owner's call:** no.
- **Reason:**
  - With knots plus Fourier terms, the seasonality would be counted twice.
  - A flexible baseline can absorb ad effects when budgets follow the trend. Models 1–2 already gave about 15 points of the ads' credit to the baseline.
  - Knot values in the hidden 13 weeks would be set by the prior alone, which would spoil the holdout score.
  - In the test run, knots=1 gave 1.6% hidden-weeks error, the same as Model 3.

**4. Promotions and one-off events**
- **Recommendation:**
  - **Promotions:** a **non-media treatment** (Meridian's place for "things the business does that change sales") with `non_media_baseline_values={"promotion_discount": 0}`, i.e. compared with "no discount". Use a **positive** contribution prior, TruncatedNormal(0, 0.2, 0, 1): a sale adds 0–40% of revenue, median about 13%.
  - **One-off events:** plain **controls** with Meridian's default prior.
  - Never use branded search, sessions or anything else ads cause.
- **Alternative:** promotions as a plain control, or Meridian's default promotion prior, which is signed and has scale 0.1.
- **Owner's call:** **yes** (it is a prior).
- **Reason:**
  - Promotions are set by the business, not caused by the ads, so adjusting for them is correct either way.
  - The treatment route reports the promotion effect directly.
  - Model 3 showed the cost of a promotion prior that is too tight: it silently ran at HalfNormal(0.2) and its estimate ended up 4.6 prior standard deviations away. Real brands' sales can be 10–30% of revenue.
  - 0.2 is twice Meridian's default scale and isn't tuned to the demo (truth 5%).
- **Check before building:** verify on 2.3.0 that `contribution_n` accepts the truncated-positive form.

**5. Priors**
- **(a) ROI prior: keep LogNormal(0.2, 0.9) for every campaign.**
  - **Owner's call:** no.
  - **Reason:** it is both Meridian's default and Model 3's frozen prior. In Meridian it sits *directly* on the ROI, so no conversion is needed.
  - **Consequence:** when the data are weak, Models 3 and 4 both fall back to the same prior and will "agree" for that reason alone. Always show the "how much the data taught us" ratio next to any Model 3–4 agreement (see risk 4).
- **(b) Carry-over:**
  - **Recommendation:** `max_lag=3`, which gives 4 weekly weights, the same as Model 3's 4 weeks. Meridian counts lag 0 to `max_lag`, so its default of 8 would mean 9 weeks. Use `max_lag=7` when a TV campaign is present (8 weeks). For the decay itself, use **Beta(1, 3)** (Model 3's frozen carry-over prior).
  - **Alternative:** Meridian's Uniform(0, 1).
  - **Owner's call:** **yes**.
  - **Reason (measured):**
    - With Uniform, Search_Brand's decay settles at about 0.46 a week. That is mostly the prior's middle, because weekly data can't pin it down.
    - Meridian's calibration-window ROI then translates into a whole-period ROI of **3.88** (2.96–5.87) against a true 3.0. With Beta(1,3) it is **3.59** (2.84–5.05), and the overall error is 0.46 instead of 0.48.
    - The mechanism: when the window's spend is removed, the carry-over from earlier weeks remains, so a long decay makes in-window and whole-period ROIs differ.
    - Beta(1,3) is a shared TrueMix assumption about carry-over, not about curve shape, so it doesn't make the shape question less independent.
  - **Warning:** short carry-over also matches the generator (true weekly decays 0.02–0.26), so part of the gain is "our own data". Uniform stays available as a later sensitivity check.
- **(c) Curve shape: the key decision.** Two options:
  - **Option A (recommended): Meridian's default, slope fixed at 1** (always diminishing returns), with Meridian's half-point prior.
    - Pros: genuinely independent of our shape rule and of our generator, and the set-up practitioners know.
    - Measured: it ran (1–6 divergences) and beat Model 1 and its own priors on average ROI.
    - Con: it **can't** represent S-curves, so YouTube's next-dollar ROI (true 1.62 against an average of 1.2) will be missed, and so will any real campaign on the steep part of an S-curve. Model 3 vs Model 4 disagreement on video and prospecting then becomes informative: it shows how much those answers depend on the shape assumption.
  - **Option B: our channel-type rule** (`slope_m` LogNormal, median 0.9 for search, shopping and retargeting; 1.3 for video, awareness and prospecting), the same as Model 3.
    - Measured: on 2.3.0 the sampler **never moved** (4,000 of 4,000 divergent, R-hat infinite, at both 0.9 and 0.95). Using it would need debugging (starting values, half-point prior, step size), with no guarantee.
    - Even if it worked, Models 3 and 4 would share the shape assumption that mirrors our generator, and their agreement would prove little.
  - **Owner's call:** **yes**.
  - **My recommendation:** A as the main model. B as a sensitivity run only if it can be made to sample within half a day; otherwise record "not runnable on 2.3.0".
- **(d) Half-point, controls, noise, intercept: keep Meridian's defaults.**
  - Half-point: ec TruncatedNormal(0.8, 0.8, 0.1, 10) × median weekly spend.
  - Controls: Normal(0, 5) on standardised controls. Noise: HalfNormal(5).
  - **Owner's call:** no, unless the prior check below fails.
  - **Reason:** independence. Unlike Model 3, Meridian's ads' share comes straight from the ROI prior times spend, so loose control priors can't produce the −35% to 122% ads shares that forced Model 3's change.
  - Run the same prior predictive checks (simulating data from the priors alone, before fitting) and log them. If simulated weekly revenue goes above 3× the best week, change it only under the after-freeze rule (before any fit, written reason, no answer key).

**6. Average and next-dollar ROI: compute ours; use Meridian's as a cross-check**
- **Recommendation:** in the main environment, rebuild Meridian's media effect per posterior draw: normalised geometric carry-over, then Hill curve, then the effect size, on Meridian's scalings. Then:
  - **verify it reproduces Meridian's `Analyzer.incremental_outcome`** to about 1e-6 relative, as Model 3's `media_effect` was checked against PyMC-Marketing;
  - compute the average ROI on training weeks (per draw: Σ contribution ÷ Σ spend);
  - compute the **next-dollar ROI with `common.marginal_roi_by_simulation(..., grain="weekly")`**: +10% over the last 13 weeks of **all** data;
  - build response curves per day with `per_day`, and `mroi_spend_level` from the same window.
  - Meridian's own `marginal_roi(incremental_increase=0.1, selected_times=last 13 weeks)` is only printed as a check, not saved; expect it within about 10%.
- **Alternative:** save Meridian's own numbers.
- **Owner's call:** no.
- **Reason:** Meridian's mROI applies the spend increase across the whole period, and how `selected_times` splits the increase from the outcome still needs checking on 2.3.0. Only identical definitions make the agree / pays-back labels like-for-like. Model 3 needed the same fix (results review #1).

**7. Holdout and leakage**
- **Recommendation:** `HoldoutSpec([DateRange(first hidden Monday, last Monday)])` over the same last 13 weeks (demo: 2026-08-24 to 2026-11-16), so `compare`'s same-full-weeks score works unchanged. Hidden-week predictions are computed by our own reconstruction (baseline + controls + promotions + media, put back on the revenue scale) and checked against Meridian's `expected_outcome`.
  - **Pre-registered leakage test:** replace the hidden weeks' revenue with random numbers and refit with the quick settings. The hidden-week predictions must move by less than 0.5%. This guards against the KPI-scaling leak: the scaling uses all weeks, but the priors are so wide that the leak should carry no real information.
- **Alternative:** fit on the 91 training weeks only and extend the model ourselves.
- **Owner's call:** no.
- **Reason:** it uses the library's documented holdout, and the test shows the leak is harmless rather than assuming it.

**8. Lift-test calibration**
- **Recommendation: LT-001 only.**
  - Search_Brand's ROI prior becomes **LogNormal(ln 3.435 = 1.234, 0.117)**: the measured ROI 46,770.15 ÷ 13,614.37 = 3.435, with standard error 5,452.62 ÷ 13,614.37 = 0.401, i.e. 11.7% (90% range 2.84–4.16).
  - It applies **only to the test window**: `ChannelCalibrationSpec(["Search_Brand"], [DateRange("2026-03-02", "2026-03-23")])`.
  - **Definition check:** a holdout measures "sales lost when ads stop in the window" ÷ the spend in the window. That matches Meridian's calibration-window ROI, including real-world carry-over from before the test. Without the window, the in-window 3.44 would be forced onto the whole period, about 13–15% too high, because the test ran at 0.87× average spend on a concave curve.
  - **No extra widening on the demo**, so Models 3 and 4 learn equally from the test.
    - In Meridian the test *replaces* the default prior for that channel. Model 3 *multiplies* the test with the default prior. The difference is negligible: the test's precision is about 73 against the prior's 1.2 on the log scale.
  - **Real clients:** use one shared widening rule for both models. Add 0.10 to the log standard deviation for a test shorter than the carry-over, a platform-measured test (converted from platform conversions) or an old test: √(0.117² + 0.10²) = 0.154, 90% range 2.67–4.42.
  - **LT-002 keeps the default prior** and stays the independent check. `calibrated_on = "LT-001"`.
  - Read the list of tests from **one shared constant** used by both Bayesian models, so they always learn from the same tests.
  - Budget-change tests can't be used by Meridian 2.3 (see the facts above), so its `calibrated_on` lists holdouts only. Say so in `compare`.
- **Alternative:** a whole-period ROI prior from the test, or both tests.
- **Owner's call:** no (it follows the frozen Model 3 rules).
- **Measured:** LT-001 moved Search_Brand's average ROI from 0.94–1.00 to 3.59–3.88. Model 3 moved it from 0.94 to 2.96.

**9. Target**
- **Recommendation:** revenue only in Phase 1. Transactions later.
- **Alternative:** run transactions with `kpi_type="non_revenue"`.
- **Owner's call:** **yes** (scope).
- **Reason:** for transactions, Meridian replaces our ROI prior with its own total-contribution prior. That would be a different assumption from Model 3's, not a fair comparison, and the lift tests are on revenue anyway.

**10. Sampling and convergence**
- **Recommendation:**
  - **Quick run:** 2 chains, `n_adapt` 300, `n_burnin` 100, `n_keep` 200. It checks errors, time and memory and is never saved.
  - **Full run:** 4 chains, `n_adapt` 1,000, `n_burnin` 500, `n_keep` 1,000, target acceptance 0.9 (passed as an `immutabledict`), one allowed retry at 0.95.
  - **Long run:** `n_adapt` 2,000, `n_keep` 2,000, the default for real clients like Model 3's.
  - Fixed seed, recorded in `model_fit`.
  - Keep the rules: R-hat ≤ 1.01; bulk and tail ESS (effective sample size: how many independent draws the chains are worth) ≥ 400, **including our derived average and next-dollar ROIs**; 0 divergences; under 1% of draws with `n_steps` ≥ 1,023.
  - **BFMI can't be computed from Meridian's saved statistics:** record "not available".
  - Add a test that the settings we ask for are the ones the sampler used (`n_keep`, chains and adaptation read back from the posterior); that was the PyMC bug.
- **Alternative:** relax the divergence rule for Meridian.
- **Owner's call:** **yes**: approve the BFMI exception. Decide in advance what happens if the full run still has 1–6 divergences after the retry. My recommendation: **try the long adaptation (2,000) before relaxing anything; if it still fails, the run is refused, as the frozen rule says**. Don't loosen the rule to fit the result.

**11. Runs**
1. Prior only: `sample_prior`, giving `prior_roi` / `prior_mroi` and the posterior-to-prior width on the log scale.
2. Quick run.
3. Full calibrated run (`meridian_mmm`, a voter).
4. Full uncalibrated run (`meridian_mmm_uncalibrated`, a check only, never a voter when the calibrated run exists, like Model 3's twin).
5. Sensitivity: Option B shapes, if runnable; printed, not saved.
6. Leakage test (decision 7).

**12. Success targets and benchmarks**
- **Recommendation:** freeze the same demo targets as Model 3, plus one more: "average-ROI error below its own prior-only error". Don't lower the next-dollar coverage target because of Option A. If YouTube's miss makes it fail, that is an informative, honest result.
- **Benchmarks:**
  - **Heusch (10 versions × calibrated + uncalibrated, about 20 runs of about 1.5 minutes) fits on day 5.** Reuse the Model 3 Heusch plan's pass marks, committed before the run. TV needs `max_lag=7`.
  - **Conjura round 2 (39 brands) is deferred to January.** It is about 80 runs, plus whatever goes wrong on real data, and it would push the AI layer out.
- **Owner's call:** **yes** (the benchmark scope).

## Draft FROZEN block (paste into CLAUDE.md after approval)
```
**Model 4 (Google Meridian): design, priors, targets and run rules: FROZEN <date>, before the first full run**
(statistics review docs/stats_reviews/2026-12-17-meridian-design.md). Changing any of these after seeing results needs a written reason here.
- Library: google-meridian==2.3.0 (+ tensorflow 2.21.0, tf-keras 2.21, jax/jaxlib as resolved, tfp-nightly==0.26.0.dev20260130)
  in a SEPARATE environment (.venv-meridian; requirements-meridian.txt), because Meridian needs pandas<3, numpy<2.4, arviz<0.20.
  src/measurement/meridian_fit.py (runs there: reads exported inputs, writes the posterior) + src/measurement/meridian_mmm.py
  (main .venv: exports inputs, reads the posterior, computes every contract table). MODEL = "meridian_mmm"; twin
  "meridian_mmm_uncalibrated" (a check, never a voter while the calibrated run exists). Revenue only in Phase 1.
- Inputs: prepare.to_weekly(build_inputs(...)), national, weekly x campaign. Media = SPEND (media and media_spend).
  knots = 1 (constant baseline) + our controls (trend, 3 Fourier pairs, holiday shares, one-off events as controls);
  allows_negative_aggregate_baseline = False. Promotions = non-media treatment, baseline value 0 (no discount).
- Priors: ROI LogNormal(0.2, 0.9) every campaign (Meridian default = Model 3's); Hill slope FIXED at 1 (Meridian default;
  no channel-type shape rule); half-point Meridian default TruncatedNormal(0.8, 0.8, 0.1, 10) x median weekly spend;
  carry-over geometric, normalised, Beta(1, 3), max_lag 3 (4 weekly weights; max_lag 7 when a TV campaign is present);
  controls Normal(0, 5) and noise HalfNormal(5) (Meridian defaults on standardised data); promotion contribution
  TruncatedNormal(0, 0.2, 0, 1). Prior predictive checks logged before fitting (same four as Model 3).
- Lift tests: LT-001 only -> Search_Brand ROI prior LogNormal(ln 3.435, 0.117) over the test window
  (ChannelCalibrationSpec, DateRange 2026-03-02 to 2026-03-23, Monday-dated weeks, inclusive). LT-002 independent.
  calibrated_on = "LT-001". Same test list constant as Model 3. No extra widening on the demo; real clients:
  + 0.10 log-SD (in quadrature) for short, platform-measured or old tests, the same rule for Model 3.
- Holdout: last 13 weeks via HoldoutSpec (KPI hidden, media kept). Leakage test: scrambling hidden-week revenue moves
  hidden-week predictions < 0.5% (quick settings).
- Derived numbers: our own reconstruction of the media effect, verified against Analyzer.incremental_outcome (<= 1e-6 relative);
  average ROI on training weeks per draw; next-dollar ROI by common.marginal_roi_by_simulation (+10%, last 13 weeks of all
  data); Meridian's own mROI printed as a check only; range_type "90% credible interval"; prior-only columns and log-scale
  posterior-to-prior width saved.
- Runs: prior only; quick (2 chains, adapt 300, burn-in 100, keep 200; never saved); full calibrated and full uncalibrated
  (4 chains, adapt 1,000, burn-in 500, keep 1,000, target acceptance 0.9 as an immutabledict, one retry at 0.95; long run
  adapt 2,000 / keep 2,000 for real clients); sensitivity with the channel-type slope prior if it samples (printed, not saved).
  Seed fixed and recorded.
- Convergence (refuse with a plain UserError, save nothing): R-hat <= 1.01; bulk and tail ESS >= 400 incl. derived ROIs;
  0 divergences; < 1% of draws with n_steps >= 1,023; BFMI NOT AVAILABLE in Meridian (recorded as such). A test checks
  the sampler used the settings asked for.
- Success targets (demo, revenue), written before any result:
  - same-12-weeks hidden error within 0.5 points of Models 1-2;
  - Search_Brand average-ROI 90% range contains 3.0;
  - average-ROI error below Model 1's 0.74 AND below Meridian's own prior-only error;
  - truth inside the 90% range for >= 5 of 7, average and next-dollar;
  - rank match reported, not a target; LT-002 shown as it comes out.
  - Expected from the design review's preview: YouTube's next-dollar ROI missed (a fixed concave curve can't exceed the
    average); Retargeting over-credited; error well above Model 3's 0.19 (no shape rule).
- Benchmark: Heusch, 10 versions, calibrated + uncalibrated, pass marks of the Model 3 Heusch plan, committed before the run.
  Conjura round 2: January.
```

## Build plan (5 working days)
- **Day 1: environment and the owner's decisions.**
  - Create `.venv-meridian` (about 10 minutes; about 1.5 GB on disk) and `requirements-meridian.txt`.
  - Run the quick run on the demo, plus the prior predictive checks.
  - Owner approves decisions 4, 5b, 5c, 9, 10 and 12, then the FROZEN block is pasted.
  - Check the open API points: the `contribution_n` positive form, the `marginal_roi` `selected_times` semantics, and the non-media baseline.
- **Day 2: the bridge.**
  - Export inputs; `meridian_fit.py`; read the posterior back.
  - Reconstruct the media effect and predictions, verified against Meridian's analyzer.
  - Leakage test; tests for the settings and priors (do the built priors equal the frozen ones).
- **Day 3: contracts.**
  - `model_results` (with prior-only columns and width ratio), `response_curves`, `model_predictions`, `model_decomposition`, and `model_fit` (with diagnostics, runtime and memory).
  - Convergence gate. Plug into `compare`, `trust` (names, check runs), the planner and the app names. Most of that is the engineering lane, but the twin must never vote.
- **Day 4: the real runs.**
  - Full calibrated and uncalibrated runs, plus a long-adaptation retry if divergences persist; Option B attempt (half a day at most).
  - Write the results honestly against the targets, including what changes in the advice and the planner now there are four voters.
  - Statistician results review.
- **Day 5: Heusch and buffer.**
  - Write the Heusch plan before running; about 20 runs; the results note.
  - Buffer for divergence trouble (the most likely overrun).

## Main risks
1. **Divergences (most likely to break the week).** All 5 valid full test runs had 1–6 divergences out of 4,000. That is minor by Meridian's own standards (its reviewer only checks R-hat below 1.2), but it fails our frozen rule. Plan: longer adaptation, then target acceptance 0.95. If it still fails, the run is refused, and the owner decides with eyes open whether Meridian gets a documented exception. Don't loosen the rule quietly.
2. **The installation is fragile.** It depends on a pinned *nightly* TensorFlow Probability build and a separate environment that must be kept in step. Pin everything, and record the exact `pip freeze` of `.venv-meridian` *inside its own requirements file* (that's fine there, unlike the app's file).
3. **Option A misses S-curves on purpose.** Expect YouTube's next-dollar ROI to be wrong, and the next-dollar coverage target to be at risk. The disagreement with Model 3 on video and prospecting is the information. The write-up must say that the shape assumption, not the data, decides those answers.
4. **Two Bayesian models with the same ROI prior agree for free when the data are weak.** Show the width ratio next to every agreement. Consider counting Models 3 and 4 as one "evidence" vote when both are mostly prior (more than 0.7).
5. **A fourth voter changes the channel manager's screen.** The unanimity rules (grow / trim only when every model's range clears the break-even; consensus moves only where every model gains) get stricter, so some of the demo's 4 trims may become "keep". That is safer, not wrong, but re-run the careful-planner benchmark (its "never lost money" claim was measured with 3 models) and report any verdict changes.
6. **Calibration translation.** The whole-period Search_Brand ROI depends on the carry-over prior (3.88 vs 3.59 vs a true 3.0). A real test's window, carry-over and audience share all matter. Keep the shared widening rule for real clients.
7. **Repeating Model 3's mistakes:**
   - settings silently ignored: test that they reach the sampler;
   - profile priors not read: test that the built priors equal the frozen ones;
   - the wrong next-dollar window: use the shared function;
   - coverage presented as accuracy: show the prior-only row and range widths;
   - R² compared across grains.
   All are guarded above.
8. **Scope.** One week fits the demo plus Heusch. Conjura round 2, transactions, geo data and a Meridian-native time-varying baseline are all deferred. Say so in the README status table.
