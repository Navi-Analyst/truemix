"""
common.py: small helpers every model in Measurement shares.

Each model (regression, ridge, and later PyMC-Marketing and Meridian) only has to
do its own maths. Everything around it lives here once:

  target_from_command_line()            the optional 2nd word: revenue / transactions
  current_spend(inputs)                 each campaign's "current" daily spend (last 90 days)
  marginal_roi(curve, level)            return on the NEXT 10% of spend, from a response curve
  fit_summary(inputs, mape, r2, ...)    the one-row model_fit table
  save_model_outputs(...)               saves model_results, response_curves, model_fit
  lift_test_predictions(...)            what each holdout test should measure, per the model (go-dark loss)
  cost_per_result(roi, low, high)       turns "results per $1" into "$ per extra result"
  show_results(...)                     the printout at the end of each model run
  answer_key(client)                    demo only: the true values from truth.json

Two kinds of ROI are reported for every campaign:
  roi   AVERAGE ROI: all the revenue the campaign earned / all its spend. It compares
        today with spending nothing, which the data rarely show, so it is hard to measure.
  mroi  MARGINAL ROI: what the next 10% of spend at today's level would return. This is
        what budget decisions need, and the data measure it better. Below 1 means the
        next dollar earns back less than a dollar, even if the average ROI is high.
"""

import json
import sys

import numpy as np
import pandas as pd

from src.core.paths import client_paths
from src.core.tables import save_rows

MROI_RECENT_DAYS = 90   # "current" spend = average daily spend over the last 90 days
MROI_RECENT_WEEKS = 13  # the same "recent" window for weekly models (13 weeks = 91 days)
MROI_STEP = 0.10        # marginal ROI = return on the next 10% of spend
DAYS_PER = {"daily": 1, "weekly": 7}
# Lift tests the Bayesian models (PyMC-Marketing and Meridian) learn from: always the same list, so they
# learn equally. Demo: LT-001 only; LT-002 stays an independent check.
CALIBRATE_ON = ["LT-001"]


def recent_periods(grain):
    """How many rows make up the "recent" window (about 90 days) at this grain."""
    return MROI_RECENT_WEEKS if grain == "weekly" else MROI_RECENT_DAYS


def per_day(values, grain):
    """Convert per-period amounts to daily-equivalent ones. Every model stores response curves and
    spend levels PER DAY, so a weekly model's curves line up with the daily models' on one chart."""
    return values / DAYS_PER[grain]


def target_from_command_line():
    """The optional second word after the client name, e.g. 'transactions'. None = profile default."""
    return sys.argv[2] if len(sys.argv) > 2 else None


def answer_key(client, field="true_roi"):
    """Demo clients only: a true value per campaign from truth.json, e.g. 'true_roi' or 'true_mroi'.
    None for real clients (no answer key)."""
    path = client_paths(client)["data"] / "_truth" / "truth.json"
    if not path.exists():
        return None
    return {c["campaign"]: c[field] for c in json.loads(path.read_text())["campaigns"] if field in c}


def current_spend(inputs):
    """Each campaign's average spend per period (day or week) over the last ~90 days: the level
    marginal ROI is measured at."""
    return inputs["spend"].iloc[-recent_periods(inputs.get("grain", "daily")):].mean()


def marginal_roi(curve, level):
    """Return per extra $1 if daily spend went from `level` to 10% more.
    `curve(spend)` gives the steady daily result at that daily spend; it may return one value
    per model (e.g. ridge's kept models), and then one marginal ROI per model comes back."""
    if level <= 0:
        return np.nan
    return (np.asarray(curve(level * (1 + MROI_STEP))) - np.asarray(curve(level))) / (level * MROI_STEP)


def marginal_roi_by_simulation(predict, spend, campaign, grain="daily"):
    """Next-dollar ROI for ANY model, by replaying history: raise `campaign`'s actual spend by 10%
    on each of the last 90 days, ask the model for its prediction, and divide the extra result by
    the extra spend. Needed when a campaign has no single fixed curve (e.g. a multiplicative
    baseline makes its effect depend on season and promotions).
    `predict(spend_table)` returns the model's daily predictions: one row of days, or one row per
    posterior draw. Returns one marginal ROI per draw (or one number).
    The extra effect that carries over after the last day is left out (under 2% here)."""
    bumped = spend.copy()
    n_recent = recent_periods(grain)
    recent = bumped.index[-n_recent:]
    extra_spend = bumped.loc[recent, campaign].sum() * MROI_STEP
    if extra_spend <= 0:
        return np.nan
    bumped.loc[recent, campaign] *= 1 + MROI_STEP
    extra = np.asarray(predict(bumped)) - np.asarray(predict(spend))
    return extra[..., -n_recent:].sum(axis=-1) / extra_spend


GO_DARK = "result lost while off, in the test weeks, per $ not spent"


def lift_test_predictions(client, model, inputs, effect, scale=None):
    """What the model predicts each HOLDOUT lift test on this target would measure, saved to model_lift_tests.
    A holdout turns the campaign off for its own weeks; carry-over from earlier spend keeps working, and
    the test counts what is lost during those weeks. So: set the campaign's spend to 0 in the test's
    periods, and divide the drop in the model's predicted result over those periods by the spend removed.
    (Before 2026-12-20 the check used the model's CREDIT in those weeks, 10-25% higher; stats review #2.)
      effect(campaign, spend_array) -> the campaign's contribution per period: (periods,) or (draws, periods)
      scale: optional {campaign: (low, high) multipliers} for a model whose range isn't made of draws (Model 1).
    Budget-change tests are compared with next-dollar ROI elsewhere and are skipped here."""
    from src.core.tables import load_table
    try:
        tests = load_table(client, "lift_tests")
    except FileNotFoundError:
        tests = pd.DataFrame(columns=["test_id", "campaign", "target", "test_type", "start_date", "end_date"])
    tests = tests[(tests["target"] == inputs["target"]) & (tests["test_type"] == "holdout")
                  & tests["campaign"].isin(inputs["spend"].columns)]
    dates = pd.to_datetime(pd.Series(inputs["dates"])).to_numpy()
    rows = []
    for _, t in tests.iterrows():
        window = (dates >= np.datetime64(pd.Timestamp(t["start_date"]))) & (dates <= np.datetime64(pd.Timestamp(t["end_date"])))
        spend = inputs["spend"][t["campaign"]].to_numpy(float)
        removed = spend[window].sum()
        if not window.any() or removed <= 0:
            continue
        dark = spend.copy()
        dark[window] = 0.0
        lost = (np.asarray(effect(t["campaign"], spend)) - np.asarray(effect(t["campaign"], dark)))[..., window].sum(-1)
        roi = np.atleast_1d(lost / removed)
        mid = float(np.median(roi))
        lo, hi = (mid * scale[t['campaign']][0], mid * scale[t['campaign']][1]) if scale else (float(np.percentile(roi, 5)), float(np.percentile(roi, 95)))
        rows.append({"model": model, "target": inputs["target"], "test_id": t["test_id"], "campaign": t["campaign"],
                     "measure": GO_DARK, "roi": mid, "roi_low": lo, "roi_high": hi})
    columns = ["model", "target", "test_id", "campaign", "measure", "roi", "roi_low", "roi_high"]
    table = pd.DataFrame(rows, columns=columns)
    if table.empty:                                   # no tests: remove this model's old rows, if any
        try:
            old = load_table(client, "model_lift_tests")
        except FileNotFoundError:
            return table
        keep = ~((old["model"] == model) & (old["target"] == inputs["target"]))
        if not keep.all():
            from src.core.tables import save_table
            save_table(old[keep], client, "model_lift_tests")
        return table
    save_rows(table, client, "model_lift_tests")
    return table


def check_convergence(d):
    """The frozen convergence rules for the Bayesian models (Model 3 PyMC-Marketing, Model 4 Meridian).
    Returns a list of plain-English failures (empty = pass). A model that can't measure a check leaves its
    key out (Meridian saves no energy statistic, so it has no BFMI: owner-approved exception, 2026-12-18)."""
    fails = []
    if not d["rhat_max"] <= 1.01:
        fails.append(f"R-hat {d['rhat_max']:.3f} is above 1.01 (the chains disagree)")
    if not min(d["ess_bulk_min"], d["ess_tail_min"]) >= 400:
        fails.append(f"effective sample size {min(d['ess_bulk_min'], d['ess_tail_min']):.0f} is below 400")
    if d["divergences"] != 0:
        fails.append(f"{d['divergences']} divergences (the sampler hit regions it couldn't explore)")
    if "bfmi_min" in d and not d["bfmi_min"] > 0.3:
        fails.append(f"BFMI {d['bfmi_min']:.2f} is not above 0.3")
    if d["max_treedepth_share"] > 0.01:
        fails.append(f"{d['max_treedepth_share']:.1%} of steps hit the maximum tree depth (limit 1%)")
    if "derived_rhat_max" in d and not d["derived_rhat_max"] <= 1.01:
        fails.append(f"R-hat of the derived ROIs {d['derived_rhat_max']:.3f} is above 1.01")
    if "derived_ess_min" in d and not d["derived_ess_min"] >= 400:
        fails.append(f"effective sample size of the derived ROIs {d['derived_ess_min']:.0f} is below 400")
    return fails


def derived_convergence(roi, mroi, chains):
    """The frozen rule also covers the DERIVED numbers: chains must agree on each campaign's average and
    next-dollar ROI, with enough effective samples. roi, mroi: draws x campaigns, draws in chain order."""
    import arviz as az
    import xarray as xr
    mroi = mroi[:, ~np.isnan(mroi).all(axis=0)]                    # paused campaigns have none to check
    data = xr.Dataset({k: xr.DataArray(v.reshape(chains, -1, v.shape[1]), dims=("chain", "draw", f"{k}_campaign"))
                       for k, v in {"roi": roi, "mroi": mroi}.items()})
    pick = lambda result, how: how(np.concatenate([np.asarray(result[k]).ravel() for k in ("roi", "mroi")]))
    return {"derived_rhat_max": float(pick(az.rhat(data), np.max)),
            "derived_ess_min": float(min(pick(az.ess(data, method="bulk"), np.min),
                                         pick(az.ess(data, method="tail"), np.min)))}


def lift_test_rows(tests, target, use, grain="weekly"):
    """Lift tests in the form a calibrated model needs: ONE row per test, never one row per week
    (several rows would count one study as several and make the model too sure of it).
    Per period of the model's grain:
      x       = spend per period during the test
      delta_x = the spend change per period (a holdout: minus the spend)
      delta_y = the extra result per period, signed like the spend change (a holdout: negative)
      sigma   = the test's standard error per period
    Only tests in `use` (e.g. ["LT-001"]), with a known type and measured on this run's target."""
    t = tests[tests["test_id"].isin(use) & (tests["target"] == target) & tests["test_type"].notna()].copy()
    periods = ((t["end_date"] - t["start_date"]).dt.days + 1) / DAYS_PER[grain]
    sign = np.sign(t["spend_change"])
    return pd.DataFrame({"test_id": t["test_id"], "campaign": t["campaign"],
                         "x": t["spend_in_test"] / periods, "delta_x": t["spend_change"] / periods,
                         "delta_y": t["incremental_result"] * sign / periods,
                         "sigma": t["standard_error"] / periods}).reset_index(drop=True)


def fit_summary(model, inputs, holdout_mape, r2, calibrated_on="", grain="daily", **extra):
    """The one-row model_fit table every model writes. `extra` adds model-specific columns.
    calibrated_on: the lift-test IDs the model learned from, e.g. "LT-001" ("" for none).
    grain: "daily" or "weekly" (a weekly model's predictions and decomposition are dated by week start)."""
    return pd.DataFrame([{"model": model, "target": inputs["target"], "data_version": inputs["data_version"],
                          "calibrated_on": calibrated_on, "grain": grain,
                          "train_start": inputs["dates"][0].date(),
                          "train_end": inputs["dates"][-1].date(),
                          "holdout_mape": holdout_mape, "r2": r2,
                          "holdout_days": inputs["holdout_days"], **extra}])


def predictions_table(model, inputs, predicted):
    """One row per period (day, or week for weekly models): the actual target and the model's
    prediction from its TRAINING fit (so the hidden last periods are a true out-of-sample test)."""
    n = len(inputs["dates"])
    hidden = inputs.get("holdout_periods", inputs["holdout_days"])     # rows, whatever the grain
    return pd.DataFrame({"model": model, "target": inputs["target"], "date": inputs["dates"],
                         "actual": inputs["y"].to_numpy(), "predicted": np.asarray(predicted),
                         "is_holdout": np.arange(n) >= n - hidden})


def decomposition_parts(inputs, X, coefs, first_media, media_coefs=None):
    """For an ADDITIVE model (prediction = X @ coefs): each component's contribution on each day.
    Campaigns use `media_coefs` (e.g. clipped at 0, as for the ROIs); "baseline" is everything else
    (intercept, trend, season, holidays), so the parts always add up to the prediction."""
    campaigns, controls = list(inputs["spend"].columns), list(inputs["controls"].columns)
    media_coefs = coefs[first_media:] if media_coefs is None else media_coefs
    parts = {c: media_coefs[i] * X[:, first_media + i] for i, c in enumerate(campaigns)}
    if "promotion_discount" in controls:
        k = 1 + controls.index("promotion_discount")
        parts["promotions"] = coefs[k] * X[:, k]
    parts["baseline"] = X @ coefs - sum(parts.values())
    return parts


def decomposition_table(model, inputs, parts):
    """Long table (model, target, date, component, contribution) from {component: daily values}."""
    return pd.concat([pd.DataFrame({"model": model, "target": inputs["target"], "date": inputs["dates"],
                                    "component": name, "contribution": np.asarray(values, dtype=float)})
                      for name, values in parts.items()], ignore_index=True)


def save_model_outputs(client, results, curves, fit_row, predictions, decomposition):
    """Save one model's five tables, replacing only that model + target's earlier rows."""
    save_rows(results, client, "model_results")
    save_rows(curves, client, "response_curves")
    save_rows(fit_row, client, "model_fit")
    save_rows(predictions, client, "model_predictions")
    save_rows(decomposition, client, "model_decomposition")


def cost_per_result(roi, roi_low, roi_high):
    """For counts (orders, leads...): $ per extra result = 1 / ROI.
    A HIGH ROI means a LOW cost, so the range flips. Blank when the model finds no positive effect."""
    cost = lambda r: (1 / r).where(r > 0)
    return cost(roi), cost(roi_high), cost(roi_low)


def show_results(client, inputs, results, fit_row):
    """Print a model's ROIs (or cost per result), its ranges, and its holdout accuracy."""
    pd.set_option("display.width", 220)
    name = inputs["target_info"]["result_name"]
    range_type = results["range_type"].iloc[0]
    table = results[["campaign", "platform", "spend", "adstock_decay"]].copy()

    if inputs["target_info"]["is_money"]:
        table[["avg_roi", "avg_low", "avg_high"]] = results[["roi", "roi_low", "roi_high"]].to_numpy()
        table[["next_$_roi", "next_low", "next_high"]] = results[["mroi", "mroi_low", "mroi_high"]].to_numpy()
        table["platform_says"] = (inputs["reported_value"].reindex(table["campaign"]).to_numpy()
                                  / table["spend"])
        if inputs["target"] == "revenue" and answer_key(client):
            table["true_avg"] = table["campaign"].map(answer_key(client))
            table["true_next"] = table["campaign"].map(answer_key(client, "true_mroi"))
        print(f"\nTarget: {inputs['target']}   ({name} per $1 of spend. avg = all spend so far; "
              f"next_$ = the next 10% of spend at today's level. Ranges = {range_type})")
    else:
        cost, low, high = cost_per_result(results["roi"], results["roi_low"], results["roi_high"])
        table[f"avg_cost_per_{name}"], table["avg_low"], table["avg_high"] = cost, low, high
        cost, low, high = cost_per_result(results["mroi"], results["mroi_low"], results["mroi_high"])
        table[f"next_cost_per_{name}"], table["next_low"], table["next_high"] = cost, low, high
        print(f"\nTarget: {inputs['target']}   ($ per extra {name}. avg = all spend so far; "
              f"next = the next 10% of spend. Ranges = {range_type})")

    print(table.round(2).to_string(index=False))
    for w in inputs.get("warnings", []):
        print(f"\nWarning: {w}")
    print(f"\nModelling window: {inputs['dates'][0]:%Y-%m-%d} to {inputs['dates'][-1]:%Y-%m-%d} "
          f"({len(inputs['dates'])} {'weeks' if inputs['grain'] == 'weekly' else 'days'})")
    print(f"Prediction error on the hidden last {fit_row['holdout_days'][0]} days: "
          f"{fit_row['holdout_mape'][0]:.1%}   R² (whole window): {fit_row['r2'][0]:.3f}")
    print("Saved to:", client_paths(client)["results"])
