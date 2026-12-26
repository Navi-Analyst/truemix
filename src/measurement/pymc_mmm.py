"""
pymc_mmm.py: Model 3, a Bayesian marketing-mix model built with PyMC-Marketing.

What it is (design and priors are fixed in CLAUDE.md, "Model 3 design" and "FROZEN" sections):
  - The standard PyMC-Marketing model: revenue = baseline + each campaign's effect, added up.
  - WEEKLY data (Monday-Sunday) per campaign, from prepare.to_weekly (part-weeks dropped).
  - Each campaign: carry-over (geometric, up to 4 weeks, normalised) and a Hill curve
    (diminishing returns; S-shapes allowed only for video / awareness / prospecting).
  - Priors (starting assumptions) come from the business profile (model3_priors), written in
    business terms and converted here into the model's internal scaled units.
  - It can learn from lift tests: by default LT-001 (Search_Brand) only, entered as ONE row;
    LT-002 stays an independent check.

Runs (the owner's order):
  quick  : 2 chains x 200 draws. Checks errors, run time and memory. Saves NOTHING.
  full   : 4 chains x 1,000 draws (after 1,000 tuning steps). Results are saved only if every
           convergence rule passes; otherwise a plain-English UserError names the failed check.
  long   : 4 chains x 2,000 draws (after 2,000 tuning steps); the same rules. --full uses it for every client
           unless settings.json says "model3_run": "standard" (the demo does: its targets were frozen on 1,000 draws).
           Chosen 2026-12-15 after real brands: docs/benchmarks/2026-12-14-conjura-long-results.md.
  Variants: --uncalibrated (no lift tests), --neutral (same shape prior for every campaign).

Run from the project folder:
  python -m src.measurement.pymc_mmm [client] [target] [--quick | --full | --long] [--uncalibrated] [--neutral]
Default: demo_ecommerce, the profile's target, --quick.

This file is the ONLY place PyMC is imported. The app and charts never import it.
"""

import ctypes
import sys
import time
import warnings

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line
from src.core.profiles import channel_type, load_profile, shape_group
from src.core.tables import load_table
from src.measurement.prepare import build_inputs, to_weekly

MODEL = "pymc_mmm"
from src.measurement.common import CALIBRATE_ON, check_convergence   # shared with Meridian (demo: LT-001 only)
L_MAX_WEEKS = 4
SEED = 20261212
RUNS = {
    "quick": dict(chains=2, draws=200, tune=200, target_accept=0.9),
    "full": dict(chains=4, draws=1000, tune=1000, target_accept=0.9),
    "long": dict(chains=4, draws=2000, tune=2000, target_accept=0.9),     # same rules, more draws
}


# ---------------------------------------------------------------
# Inputs and priors
# ---------------------------------------------------------------

def _weekly_table(inputs):
    """One row per week: date, each campaign's spend, each control, and the target y."""
    table = pd.concat([inputs["spend"], inputs["controls"]], axis=1)
    table.insert(0, "date", inputs["dates"])
    return table.reset_index(drop=True), inputs["y"].to_numpy()


def _hill(x, slope, kappa):
    x = np.maximum(np.asarray(x, dtype=float), 1e-12)
    return x ** slope / (x ** slope + kappa ** slope)


def _labelled(values, dim):
    """A per-campaign (or per-control) array labelled with its dimension, as PyMC-Marketing expects."""
    import xarray as xr
    return xr.DataArray(np.asarray(values, dtype=float), dims=(dim,))


def _lognormal(median, sigma, dims="channel"):
    from pymc_extras.prior import Prior
    sigma = _labelled(sigma, dims) if np.ndim(sigma) else sigma
    return Prior("LogNormal", mu=_labelled(np.log(median), dims), sigma=sigma, dims=dims)


def model_config(inputs, train, profile, channel_scale, target_scale, neutral=False):
    """The frozen business-terms priors, converted into PyMC-Marketing's scaled units."""
    from pymc_extras.prior import Prior

    p = profile["model3_priors"]
    spend = inputs["spend"][train]
    campaigns = list(spend.columns)
    groups = ["neutral" if neutral else shape_group(c, inputs["platform_of"].get(c, ""), profile) for c in campaigns]
    slope = p["hill_slope"]
    slope_median = np.array([slope[g]["median"] for g in groups])
    slope_sigma = np.array([slope[g]["sigma"] for g in groups])

    # Half-point: median = 1.0 x the campaign's average (carried-over) weekly spend, in scaled units.
    kappa_median = p["half_point"]["median"] * spend.mean().to_numpy() / channel_scale

    # Size of effect: the ROI prior (LogNormal, median e^mu) turned into each campaign's maximum
    # effect "beta", using the curve at its prior medians and the campaign's actual spend.
    roi_median = np.exp(p["roi"]["mu"])
    curve_sum = np.array([_hill(spend[c].to_numpy() / channel_scale[i], slope_median[i], kappa_median[i]).sum()
                          for i, c in enumerate(campaigns)])
    beta_median = roi_median * spend.sum().to_numpy() / (target_scale * curve_sum)

    controls = list(inputs["controls"].columns)
    is_promo = np.array([c == "promotion_discount" for c in controls])
    lower = np.where(is_promo, 0.0, -10.0)                                          # a sale only adds sales
    sigma = np.where(is_promo, p["promotion"]["sigma"], p["controls"]["sigma"])     # each from its own profile entry
    return {
        "intercept": Prior("HalfNormal", sigma=1),                                    # positive baseline
        "adstock_alpha": Prior("Beta", alpha=p["adstock_weekly"]["alpha"], beta=p["adstock_weekly"]["beta"], dims="channel"),
        "saturation_slope": _lognormal(slope_median, slope_sigma),
        "saturation_kappa": _lognormal(kappa_median, p["half_point"]["sigma"]),
        "saturation_beta": _lognormal(beta_median, p["roi"]["sigma"]),
        "gamma_control": Prior("TruncatedNormal", mu=0, sigma=_labelled(sigma, "control"), lower=_labelled(lower, "control"),
                               dims="control"),
        "likelihood": Prior("Normal", sigma=Prior("HalfNormal", sigma=p.get("noise", {}).get("sigma", 2)), dims="date"),
    }, groups


def _carry_over(profile, inputs):
    """Carry-over length (weeks) and normalisation, from the profile (defaults: 4 weeks, normalised).
    The longer TV length applies to the whole model as soon as one campaign is TV."""
    a = profile["model3_priors"].get("adstock_weekly", {})
    has_tv = any(channel_type(c, inputs["platform_of"].get(c, ""), profile) == "tv" for c in inputs["spend"].columns)
    weeks = a.get("max_weeks", L_MAX_WEEKS)
    return int(a.get("max_weeks_tv", weeks) if has_tv else weeks), bool(a.get("normalize", True))


def _new_mmm(table, campaigns, controls, carry_over, config=None):
    from pymc_marketing.mmm import MMM, GeometricAdstock, HillSaturation
    l_max, normalize = carry_over
    return MMM(date_column="date", channel_columns=campaigns, control_columns=controls,
               adstock=GeometricAdstock(l_max=l_max, normalize=normalize), saturation=HillSaturation(),
               yearly_seasonality=None, time_varying_intercept=False, model_config=config)


def _drop_untrained_campaigns(inputs):
    """Leave out campaigns with no spend in the training weeks (e.g. launched in the hidden last weeks):
    there is nothing to learn from, and the sampler can't start. Says so in the warnings."""
    spend = inputs["spend"]
    idle = list(spend.columns[spend.iloc[:-inputs["holdout_periods"]].sum() <= 0])
    if len(idle) == spend.shape[1]:
        raise UserError("No campaign has any spend in the weeks the model learns from, so Model 3 can't run.")
    if not idle:
        return inputs
    return {**inputs, "spend": spend.drop(columns=idle), "warnings": inputs["warnings"] + [
        f"Left out of Model 3, because they had no spend in the weeks it learns from: {', '.join(idle)}."]}


def build(client, target=None, calibrated=True, neutral=False, profile=None, extra_tests=None):
    """Build (not fit) Model 3 on the training weeks. Returns the model and everything needed later.
    `profile` replaces the client's business profile (used only to test a proposed prior change).
    `extra_tests`: extra calibration rows in lift_test_rows' form (test_id, campaign, x, delta_x, delta_y, sigma),
    e.g. an imagined test for the "what if" estimate; never saved as a real test."""
    inputs = _drop_untrained_campaigns(to_weekly(build_inputs(client, target)))
    profile = profile or load_profile(client)
    carry_over = _carry_over(profile, inputs)
    table, y = _weekly_table(inputs)
    n, h = len(y), inputs["holdout_periods"]
    train = np.arange(n) < n - h
    campaigns, controls = list(inputs["spend"].columns), list(inputs["controls"].columns)
    X_train, y_train = table[train].reset_index(drop=True), pd.Series(y[train], name="y")

    # 1) A first build with default priors, only to read the exact scales the model uses.
    probe = _new_mmm(X_train, campaigns, controls, carry_over)
    probe.build_model(X_train, y_train)
    scales = probe.get_scales_as_xarray()
    channel_scale = np.asarray(scales["channel_scale"].sel(channel=campaigns)).astype(float).reshape(-1)
    target_scale = float(np.asarray(scales["target_scale"]))

    # 2) The real model, with the frozen priors converted to those scales.
    config, groups = model_config(inputs, train, profile, channel_scale, target_scale, neutral)
    mmm = _new_mmm(X_train, campaigns, controls, carry_over, config)
    mmm.build_model(X_train, y_train)

    rows = []
    if calibrated:
        from src.measurement.common import lift_test_rows
        try:
            tests = load_table(client, "lift_tests")
        except FileNotFoundError:
            tests = None
        if tests is not None:
            rows.append(lift_test_rows(tests, inputs["target"], CALIBRATE_ON, grain="weekly"))
    if extra_tests is not None:
        rows.append(extra_tests)
    rows = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["test_id", "campaign"])
    rows = rows[rows["campaign"].isin(campaigns)]
    used = list(rows["test_id"])
    if len(rows):                                    # one call with every test row
        mmm.add_lift_test_measurements(rows.rename(columns={"campaign": "channel"})
                                           [["channel", "x", "delta_x", "delta_y", "sigma"]])
    return {"mmm": mmm, "inputs": inputs, "table": table, "y": y, "train": train, "campaigns": campaigns,
            "controls": controls, "channel_scale": channel_scale, "target_scale": target_scale,
            "groups": groups, "calibrated_on": ",".join(used), "neutral": neutral,
            "name": model_name(calibrated), "carry_over": carry_over, "config": config}


# ---------------------------------------------------------------
# The model's maths, per posterior draw (verified to reproduce PyMC-Marketing's own numbers)
# ---------------------------------------------------------------

def _draws(model, name, group="posterior"):
    return _per_draw(model["mmm"].idata[group][name])


def media_effect(model, spend, group="posterior"):
    """Each campaign's contribution, per draw and week, in REAL money:
    carry-over (normalised geometric, up to the model's carry-over length) -> Hill curve -> size, times the revenue scale.
    `spend`: weekly spend table (weeks x campaigns, real money). Returns draws x weeks x campaigns."""
    x = np.asarray(spend, dtype=float) / model["channel_scale"]
    alpha, slope = _draws(model, "adstock_alpha", group), _draws(model, "saturation_slope", group)
    kappa, beta = _draws(model, "saturation_kappa", group), _draws(model, "saturation_beta", group)
    l_max, normalize = model["carry_over"]
    weights = alpha[:, None, :] ** np.arange(l_max)[None, :, None]
    if normalize:
        weights = weights / weights.sum(axis=1, keepdims=True)                   # normalised carry-over
    carried = sum(weights[:, lag, None, :] * np.vstack([np.zeros((lag, x.shape[1])), x[:len(x) - lag]])[None]
                  for lag in range(l_max))
    return beta[:, None, :] * _hill(carried, slope[:, None, :], kappa[:, None, :]) * model["target_scale"]


def control_effects(model, controls):
    """Each control's contribution per draw and week, in real money (draws x weeks x controls)."""
    gamma = _draws(model, "gamma_control")
    return gamma[:, None, :] * np.asarray(controls, dtype=float)[None] * model["target_scale"]


def baseline_level(model):
    """The constant baseline per draw, in real money."""
    return _draws(model, "intercept_contribution").reshape(-1) * model["target_scale"]


# ---------------------------------------------------------------
# Prior predictive checks (before fitting): do the assumptions alone look sensible?
# ---------------------------------------------------------------

def _per_draw(array):
    """Stack chain and draw into one 'sample' axis (first)."""
    a = np.asarray(array)
    return a.reshape(-1, *a.shape[2:])


def prior_checks(model, samples=1000):
    """The frozen checks on the priors alone (no data seen): ROI per campaign, ads' share of
    revenue, simulated weekly revenue, and how often 'concave' curves really are concave.
    Returns (table per campaign, dict of overall numbers)."""
    mmm, train = model["mmm"], model["train"]
    X = model["table"][train].reset_index(drop=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mmm.sample_prior_predictive(X, samples=samples, random_seed=SEED)
    prior, predictive = mmm.idata.prior, mmm.idata.prior_predictive
    spend = model["inputs"]["spend"][train].sum().to_numpy()
    media = _per_draw(prior["channel_contribution"])                     # samples x weeks x campaigns (scaled)
    roi = media.sum(axis=1) * model["target_scale"] / spend
    share = media.sum(axis=(1, 2)) / _per_draw(prior["mu"]).sum(axis=1)
    weekly = _per_draw(predictive["y"])                                   # scaled: 1.0 = the highest training week
    slope = _per_draw(prior["saturation_slope"])
    kappa = _per_draw(prior["saturation_kappa"])
    avg = (model["inputs"]["spend"][train].mean().to_numpy() / model["channel_scale"])
    # Where an S-curve bends (its inflection point); below 20% of average spend it's concave in practice.
    with np.errstate(invalid="ignore", divide="ignore"):
        bend = np.where(slope > 1, kappa * ((slope - 1) / (slope + 1)) ** (1 / slope), 0.0)
    rows = []
    for i, c in enumerate(model["campaigns"]):
        rows.append({"campaign": c, "shape_group": model["groups"][i],
                     "roi_median": np.median(roi[:, i]), "roi_5%": np.percentile(roi[:, i], 5),
                     "roi_95%": np.percentile(roi[:, i], 95),
                     "strictly_concave": np.mean(slope[:, i] <= 1),
                     "concave_in_practice": np.mean(bend[:, i] < 0.2 * avg[i])})
    overall = {"ads_share_5%": np.percentile(share, 5), "ads_share_median": np.median(share),
               "ads_share_95%": np.percentile(share, 95),
               "weekly_revenue_5%_x_max": np.percentile(weekly, 5), "weekly_revenue_95%_x_max": np.percentile(weekly, 95)}
    return pd.DataFrame(rows), overall


# ---------------------------------------------------------------
# Fitting and checks
# ---------------------------------------------------------------

def _peak_memory_mb():
    """This process's peak memory use so far (Windows), in MB; None elsewhere."""
    try:
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        get = k32.K32GetProcessMemoryInfo
        get.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        c = Counters(); c.cb = ctypes.sizeof(Counters)
        return c.PeakWorkingSetSize / 1e6 if get(k32.GetCurrentProcess(), ctypes.byref(c), c.cb) else None
    except Exception:
        return None


def fit(model, run="quick", target_accept=None):
    """Sample the posterior with the nutpie engine. Returns run time (s) and peak memory (MB)."""
    settings = {**RUNS[run], **({"target_accept": target_accept} if target_accept else {})}
    X = model["table"][model["train"]].reset_index(drop=True)
    y = pd.Series(model["y"][model["train"]], name="y")
    start = time.time()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model["mmm"].fit(X, y, random_seed=SEED, progressbar=False,
                         nuts_sampler="nutpie", **settings)     # passed directly: sample_kwargs is ignored for MCMC
    return time.time() - start, _peak_memory_mb()


def diagnostics(idata):
    """The convergence numbers the frozen rules use."""
    import arviz as az
    post = idata.posterior
    names = [v for v in ["intercept_contribution", "adstock_alpha", "saturation_slope", "saturation_kappa",
                         "saturation_beta", "gamma_control", "y_sigma"] if v in post]
    summary = az.summary(idata, var_names=names, kind="diagnostics")
    stats = idata.sample_stats
    divergent = int(np.asarray(stats["diverging"]).sum()) if "diverging" in stats else -1
    depth_flag = next((k for k in ["reached_max_treedepth", "maxdepth_reached"] if k in stats), None)
    max_depth = float(np.asarray(stats[depth_flag]).mean()) if depth_flag else float("nan")
    # BFMI per chain (energy diagnostic): mean squared step in energy / variance of energy.
    energy = np.asarray(stats["energy"]) if "energy" in stats else None
    bfmi = (float(np.min(np.mean(np.diff(energy, axis=1) ** 2, axis=1) / np.var(energy, axis=1)))
            if energy is not None else float("nan"))
    return {"rhat_max": float(summary["r_hat"].max()), "ess_bulk_min": float(summary["ess_bulk"].min()),
            "ess_tail_min": float(summary["ess_tail"].min()), "divergences": divergent,
            "bfmi_min": bfmi, "max_treedepth_share": max_depth}


def run_with_rules(client, target=None, run="full", calibrated=True, neutral=False, model=None, extra_tests=None):
    """Sample, then apply the frozen convergence rules, with the one allowed retry (a more careful
    sampler, 0.95) if a full run has divergences. `model`: already built, else it is built here.
    Returns the model, a dict (seconds, memory, diagnostics, target_accept) and the list of failed rules."""
    target_accept = RUNS[run]["target_accept"]

    def prepared():
        fresh = build(client, target, calibrated, neutral, extra_tests=extra_tests)
        prior_checks(fresh)                       # also keeps the priors-alone draws for the "(prior only)" row
        return fresh

    model = model or prepared()
    while True:
        print(f"\n  sampling ({RUNS[run]['chains']} chains x {RUNS[run]['draws']} draws after "
              f"{RUNS[run]['tune']} tuning steps, target_accept {target_accept})...")
        seconds, memory = fit(model, run, target_accept)
        print(f"  done in {seconds / 60:.1f} min" + (f"; peak memory {memory:,.0f} MB" if memory else ""))
        d = diagnostics(model["mmm"].idata)
        d.update(derived_diagnostics(model))
        if run != "quick" and d["divergences"] > 0 and target_accept < 0.95:
            print(f"  {d['divergences']} divergence(s): retrying once with target_accept 0.95 (allowed by the frozen plan)")
            target_accept = 0.95
            model = prepared()
            continue
        return model, dict(seconds=seconds, memory=memory, d=d, target_accept=target_accept), check_convergence(d)


def fit_and_save(client, target=None, calibrated=True):
    """A full run at the client's run length, saved only if every convergence rule passes (frozen rule).
    Used by the one-button refresh. Returns the list of failed rules ([] = saved)."""
    from src.core.profiles import model3_run
    run = "long" if model3_run(client) == "long" else "full"
    model = build(client, target, calibrated)
    prior_table, _ = prior_checks(model)
    model, info, fails = run_with_rules(client, target, run, calibrated, model=model)
    if not fails:
        save_results(model, info["seconds"], info["memory"], info["d"], info["target_accept"],
                     prior_table.set_index("campaign"))
        _save_posterior(model)
    return fails


WHAT_IF_WEEKS, WHAT_IF_SE_SHARE = 4, 0.15       # frozen in docs/benchmarks/2026-12-15-what-if-lift-test-plan.md


def what_if_lift_test(client, target=None, campaign=None, calibrated=True, run=None):
    """How much would a typical 4-week holdout test on `campaign` narrow its ROI ranges? (step 4a)
    Fits Model 3 as it is ("before"), imagines a test that comes back with the model's own median lift and a
    standard error of 15% of it, refits with that test ("after"). Returns one row per measure (average and
    next-dollar ROI) with before/after estimate and 90% range, and whether both runs passed the rules."""
    from src.core.profiles import model3_run
    run = run or ("long" if model3_run(client) == "long" else "full")
    before, info_b, fails_b = run_with_rules(client, target, run, calibrated)
    i = before["campaigns"].index(campaign)
    spend = before["inputs"]["spend"][campaign][before["train"]].iloc[-13:]
    x = float(spend[spend > 0].mean())
    post = before["mmm"].idata.posterior
    sel = dict(channel=campaign)
    slope, kappa, beta = (post[v].sel(**sel).values.reshape(-1) for v in ("saturation_slope", "saturation_kappa", "saturation_beta"))
    lift = float(np.median(beta * _hill(x / before["channel_scale"][i], slope, kappa) * before["target_scale"]))
    test = pd.DataFrame([{"test_id": "WHAT-IF", "campaign": campaign, "x": x, "delta_x": -x,
                          "delta_y": -lift, "sigma": WHAT_IF_SE_SHARE * lift}])
    after, info_a, fails_a = run_with_rules(client, target, run, calibrated, extra_tests=test)
    rows = []
    for label, model, fails in [("before", before, fails_b), ("after", after, fails_a)]:
        r = results_tables(model)[0].set_index("campaign").loc[campaign]
        rows.append({"when": label, "passed_rules": not fails, **{k: r[k] for k in
                     ["roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]}})
    table = pd.DataFrame(rows).set_index("when")
    out = []
    for measure, k in [("average ROI", "roi"), ("next-dollar ROI", "mroi")]:
        out.append({"target": before["inputs"]["target"], "action": "lift_test", "channel": campaign, "model": before["name"],
                    "measure": measure, **{f"{w}_{p}": table.at[w, k + s] for w in ("before", "after")
                                           for p, s in (("mid", ""), ("low", "_low"), ("high", "_high"))},
                    "reliable": bool(table["passed_rules"].all()),
                    "assumption": f"a {WHAT_IF_WEEKS}-week holdout at {x:,.0f} a week, coming back with the model's own guess "
                                  f"(lift {lift:,.0f} a week) and a standard error of {WHAT_IF_SE_SHARE:.0%}"})
    return pd.DataFrame(out)


def prior_data_conflicts(model, limit=3.0):
    """Settings where the data pulled the answer more than `limit` prior standard deviations away
    from the assumption (log scale for the curve settings). An early warning that an assumption may
    not suit this brand. Returns a list of plain-English lines."""
    post, config, out = model["mmm"].idata.posterior, model["config"], []
    labels = {"saturation_beta": "size of effect", "saturation_kappa": "half-point", "saturation_slope": "curve slope"}
    for name, label in labels.items():
        mu, sigma = np.asarray(config[name].parameters["mu"]), np.asarray(config[name].parameters["sigma"])
        z = (np.log(np.median(_per_draw(post[name]), axis=0)) - mu) / sigma
        out += [f"{c}: {label} is {z[i]:+.1f} prior SDs from its assumption" for i, c in enumerate(model["campaigns"])
                if abs(z[i]) > limit]
    sigma = np.asarray(config["gamma_control"].parameters["sigma"])
    z = np.median(_per_draw(post["gamma_control"]), axis=0) / sigma
    out += [f"control '{c}' is {z[i]:+.1f} prior SDs from its assumption" for i, c in enumerate(model["controls"])
            if abs(z[i]) > limit]
    return out


def implied_lift(model):
    """The model's own lift for each calibration test, to compare with what the test measured."""
    if not model["calibrated_on"]:
        return None
    tests = load_table(model["inputs"]["client"], "lift_tests")
    from src.measurement.common import lift_test_rows
    rows = lift_test_rows(tests, model["inputs"]["target"], model["calibrated_on"].split(","), grain="weekly")
    post = model["mmm"].idata.posterior
    out = []
    for _, r in rows.iterrows():
        i = model["campaigns"].index(r["campaign"])
        sel = dict(channel=r["campaign"])
        slope = post["saturation_slope"].sel(**sel).values.reshape(-1)
        kappa = post["saturation_kappa"].sel(**sel).values.reshape(-1)
        beta = post["saturation_beta"].sel(**sel).values.reshape(-1)
        scale = model["channel_scale"][i]
        lift = beta * (_hill((r.x + r.delta_x) / scale, slope, kappa) - _hill(r.x / scale, slope, kappa)) * model["target_scale"]
        out.append({"test": r["test_id"], "campaign": r["campaign"], "measured_per_week": r["delta_y"],
                    "model_median": float(np.median(lift)), "model_5%": float(np.percentile(lift, 5)),
                    "model_95%": float(np.percentile(lift, 95))})
    return pd.DataFrame(out)


# ---------------------------------------------------------------
# Results (only after a full run passes every convergence rule)
# ---------------------------------------------------------------

def model_name(calibrated=True):
    """Model 3's name in the results tables. The uncalibrated twin is saved alongside it."""
    return MODEL if calibrated else MODEL + "_uncalibrated"


def _spread(values, axis=0):
    return np.median(values, axis), np.percentile(values, 5, axis), np.percentile(values, 95, axis)


def derived_rois(model, group="posterior"):
    """Average ROI (training weeks) and next-dollar ROI (replaying the last 13 weeks of ALL the data,
    like the truth and Models 1-2; spend in the hidden weeks is a known input, so no leakage), one
    value per draw. A campaign with no spend in those 13 weeks is paused: it has no next-dollar ROI (blank).
    Returns two arrays: draws x campaigns."""
    from src.measurement.common import marginal_roi_by_simulation
    spend_all = model["inputs"]["spend"]
    spend_train = spend_all[model["train"]]
    roi = media_effect(model, spend_train, group).sum(axis=1) / spend_train.sum().to_numpy()
    predict = lambda table: media_effect(model, table, group).sum(axis=2)
    mroi = np.column_stack([np.broadcast_to(marginal_roi_by_simulation(predict, spend_all, c, grain="weekly"), len(roi))
                            for c in model["campaigns"]])
    return roi, mroi


def derived_diagnostics(model):
    """Chains must also agree on each campaign's derived average and next-dollar ROI (common.derived_convergence)."""
    from src.measurement.common import derived_convergence
    return derived_convergence(*derived_rois(model), model["mmm"].idata.posterior.sizes["chain"])


def results_tables(model, prior_roi=None):
    """Model 3's five standard tables (results, curves, fit row is built separately, predictions,
    decomposition), from every posterior draw. ROIs use the training weeks (what the model learned
    from); predictions and the revenue split cover all weeks (the last 13 are hidden)."""
    from src.measurement.common import decomposition_table, per_day, predictions_table, recent_periods
    inputs, train, name = model["inputs"], model["train"], model["name"]
    campaigns = model["campaigns"]
    spend_all = inputs["spend"]
    spend_train = spend_all[train]
    media_train = media_effect(model, spend_train)                       # draws x weeks x campaigns

    alpha, slope = _draws(model, "adstock_alpha"), _draws(model, "saturation_slope")
    kappa, beta = _draws(model, "saturation_kappa"), _draws(model, "saturation_beta")
    level = spend_all.iloc[-recent_periods("weekly"):].mean()            # recent weekly spend (all weeks)
    roi, mroi_all = derived_rois(model)
    has_prior = "prior" in model["mmm"].idata.children
    prior_roi_draws, prior_mroi_draws = derived_rois(model, "prior") if has_prior else (None, None)
    results, curves = [], []
    for i, c in enumerate(campaigns):
        mroi = mroi_all[:, i]
        r_mid, r_lo, r_hi = _spread(roi[:, i])
        m_mid, m_lo, m_hi = _spread(mroi)
        avg_spend = spend_train[c].mean() / model["channel_scale"][i]
        row = {"model": name, "campaign": c, "platform": inputs["platform_of"].get(c, ""),
               "target": inputs["target"], "spend": round(float(spend_train[c].sum()), 2),
               "roi": r_mid, "roi_low": r_lo, "roi_high": r_hi,
               "mroi": m_mid, "mroi_low": m_lo, "mroi_high": m_hi,
               "mroi_spend_level": round(float(per_day(level[c], "weekly")), 2),
               "contribution": float(np.median(media_train[:, :, i].sum(axis=1))),
               "adstock_decay": float(np.median(alpha[:, i])),
               "saturation": f"hill(slope={np.median(slope[:, i]):.2f}, half={np.median(kappa[:, i]) / avg_spend:.2f}x avg)",
               "shape_group": model["groups"][i],
               "range_type": "90% credible interval"}
        if has_prior:
            # What the assumptions ALONE say (before any data): the answer key's "prior only" reference.
            p_mid, p_lo, p_hi = _spread(prior_roi_draws[:, i])
            q_mid, q_lo, q_hi = _spread(prior_mroi_draws[:, i])
            row.update(prior_roi=p_mid, prior_roi_low=p_lo, prior_roi_high=p_hi,
                       prior_mroi=q_mid, prior_mroi_low=q_lo, prior_mroi_high=q_hi)
            # How much the data taught us, on a LOG scale (ROIs are ratios): 1 = learned nothing.
            row["posterior_to_prior_width"] = (np.log(r_hi) - np.log(r_lo)) / (np.log(p_hi) - np.log(p_lo))
        results.append(row)
        # Response curve, per DAY like every model: spending s a day = 7s a week, steady state.
        for s_day in np.linspace(0, spend_all[c].max() / 7, 21):
            weekly = beta[:, i] * _hill(7 * s_day / model["channel_scale"][i], slope[:, i], kappa[:, i]) * model["target_scale"]
            mid, lo, hi = _spread(per_day(weekly, "weekly"))
            curves.append({"model": name, "target": inputs["target"], "campaign": c, "spend": round(float(s_day), 2),
                           "contribution": mid, "contribution_low": lo, "contribution_high": hi})

    # Predictions and the revenue split for every week, from the same verified maths.
    media_all = media_effect(model, spend_all)
    controls = control_effects(model, inputs["controls"])
    base = baseline_level(model)
    predicted = (base[:, None] + media_all.sum(axis=2) + controls.sum(axis=2)).mean(axis=0)
    names = model["controls"]
    promo = names.index("promotion_discount") if "promotion_discount" in names else None
    parts = {c: media_all[:, :, i].mean(axis=0) for i, c in enumerate(campaigns)}
    if promo is not None:
        parts["promotions"] = controls[:, :, promo].mean(axis=0)
    others = [k for k in range(len(names)) if k != promo]
    parts["baseline"] = base.mean() + controls[:, :, others].sum(axis=2).mean(axis=0)
    return (pd.DataFrame(results), pd.DataFrame(curves), predictions_table(name, inputs, predicted),
            decomposition_table(name, inputs, parts), predicted)


def save_results(model, seconds, memory, d, target_accept, prior_roi=None):
    """Save Model 3's tables through the same contracts as Models 1-2."""
    from src.measurement.common import fit_summary, save_model_outputs
    results, curves, predictions, decomposition, predicted = results_tables(model, prior_roi)
    y, train = model["y"], model["train"]
    hidden_error = float(np.mean(np.abs(predicted[~train] - y[~train]) / y[~train]))
    r2 = float(1 - ((y[train] - predicted[train]) ** 2).sum() / ((y[train] - y[train].mean()) ** 2).sum())
    fit_row = fit_summary(model["name"], model["inputs"], hidden_error, r2, calibrated_on=model["calibrated_on"],
                          grain="weekly", seed=SEED, target_accept=target_accept,
                          draws_per_chain=int(model["mmm"].idata.posterior.sizes["draw"]), runtime_min=round(seconds / 60, 2),
                          peak_memory_mb=round(memory) if memory else None, **{k: round(v, 4) for k, v in d.items()})
    save_model_outputs(model["inputs"]["client"], results, curves, fit_row, predictions, decomposition)
    save_lift_test_predictions(model)
    return results, fit_row


def save_lift_test_predictions(model):
    """What each holdout lift test should measure, per posterior draw (common.lift_test_predictions)."""
    from src.measurement.common import lift_test_predictions
    spend = model["inputs"]["spend"]

    def effect(c, x):
        table = spend.copy()
        table[c] = x
        return media_effect(model, table)[:, :, list(spend.columns).index(c)]
    return lift_test_predictions(model["inputs"]["client"], model["name"], model["inputs"], effect)


def _save_posterior(model):
    """Keep the full posterior on this PC only (clients/<client>/models/, git-ignored)."""
    from src.core.paths import client_paths
    folder = client_paths(model["inputs"]["client"])["root"] / "models"
    folder.mkdir(exist_ok=True)
    path = folder / f"{model['name']}_{model['inputs']['target']}.nc"
    try:
        model["mmm"].idata.to_netcdf(path)
        return path
    except Exception as problem:                                         # never lose results over this
        print(f"  (posterior not saved: {problem})")
        return None


# ---------------------------------------------------------------
# Command line
# ---------------------------------------------------------------

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    client = args[0] if args else client_from_command_line()
    target = args[1] if len(args) > 1 else None
    from src.core.profiles import model3_run
    run = ("long" if "--long" in flags else
           ("long" if model3_run(client) == "long" else "full") if "--full" in flags else "quick")
    calibrated, neutral = "--uncalibrated" not in flags, "--neutral" in flags

    label = f"{run} run, {'calibrated on ' + ', '.join(CALIBRATE_ON) if calibrated else 'uncalibrated'}" \
            + (", neutral shapes" if neutral else "")
    print(f"\nModel 3 (PyMC-Marketing), {client}: {label}")
    model = build(client, target, calibrated, neutral)
    inputs = model["inputs"]
    print(f"  weekly data: {len(model['y'])} weeks ({model['train'].sum()} to learn from, "
          f"{(~model['train']).sum()} hidden); {inputs['part_weeks_dropped']} part-week(s) dropped")
    for warning in inputs["warnings"]:
        print(f"  Note: {warning}")
    print("  curve-shape groups: " + ", ".join(f"{c}={g}" for c, g in zip(model["campaigns"], model["groups"])))
    print(f"  lift tests used: {model['calibrated_on'] or 'none'}")

    prior_table, prior_overall = prior_checks(model)                    # before fitting (frozen rule)
    print("\nPrior checks (assumptions alone, before any data): " + ", ".join(
        f"{k} {v:.2f}" for k, v in prior_overall.items()))
    print(prior_table.round(2).to_string(index=False))

    model, info, fails = run_with_rules(client, target, run, calibrated, neutral, model)
    seconds, memory, d, target_accept = info["seconds"], info["memory"], info["d"], info["target_accept"]

    print("\nConvergence checks (frozen rules): " + ("ALL PASS" if not fails else f"{len(fails)} FAILED"))
    for k, v in d.items():
        print(f"  {k:22s} {v:,.3f}" if isinstance(v, float) else f"  {k:22s} {v}")
    for f in fails:
        print(f"  - {f}")
    conflicts = prior_data_conflicts(model)
    print("\nPrior-vs-data conflicts (more than 3 prior SDs): " + ("none" if not conflicts else ""))
    for line in conflicts:
        print(f"  - {line}")
    lift = implied_lift(model)
    if lift is not None:
        print("\nLift test vs the model's own implied lift (per week):")
        print(lift.round(0).to_string(index=False))

    if run == "quick":
        print("\nQuick run: nothing is saved (frozen rule). It only checks errors, time and memory.")
    elif fails:
        raise UserError("Model 3's full run did not pass the convergence checks, so its results were NOT saved:\n  - "
                        + "\n  - ".join(fails))
    elif neutral:
        # Sensitivity check: how much do next-dollar ROIs move with a neutral shape prior? (not saved as a model)
        results, *_ = results_tables(model, prior_table.set_index("campaign"))
        try:
            main = load_table(client, "model_results")
            main = main[(main["model"] == MODEL) & (main["target"] == model["inputs"]["target"])].set_index("campaign")
            moved = results.set_index("campaign")[["mroi"]].join(main[["mroi"]].rename(columns={"mroi": "mroi_channel_type_priors"}))
            moved["change"] = moved["mroi"] / moved["mroi_channel_type_priors"] - 1
            print("\nSensitivity: next-dollar ROI with NEUTRAL shapes vs the saved Model 3 (channel-type shapes):")
            print(moved.round(2).to_string())
        except (FileNotFoundError, KeyError):
            print(results[["campaign", "mroi", "mroi_low", "mroi_high"]].round(2).to_string(index=False))
        print("\nNeutral-shape run: a sensitivity check only; not saved as a model.")
    else:
        results, fit_row = save_results(model, seconds, memory, d, target_accept, prior_table.set_index("campaign"))
        path = _save_posterior(model)
        print(f"\nSaved as '{model['name']}' (hidden-weeks error {fit_row['holdout_mape'][0]:.1%}, weekly)."
              + (f" Posterior kept locally: {path.name}" if path else ""))
        print(results[["campaign", "roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]].round(2).to_string(index=False))

