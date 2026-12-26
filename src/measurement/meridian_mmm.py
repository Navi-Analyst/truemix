"""
meridian_mmm.py: Model 4, Google Meridian, seen from the main TrueMix environment.

Meridian needs older libraries than TrueMix, so it runs in its own environment (.venv-meridian; see
requirements-meridian.txt). This file never imports Meridian. It:
  1. prepares the same weekly inputs every model gets (prepare.to_weekly(build_inputs(...))),
  2. writes them, with the frozen priors (config/priors/meridian.json) and the lift-test priors, to a job folder,
  3. starts src/measurement/meridian_fit.py in the Meridian environment, which fits and writes a report back,
  4. reads the report and the per-draw arrays back, checks them against the frozen rules, and saves the five\n     standard tables (model_results, response_curves, model_fit, model_predictions, model_decomposition).

Design and frozen rules: CLAUDE.md "Model 4 (Google Meridian)" and docs/stats_reviews/2026-12-17-meridian-design.md.

Commands (revenue only in Phase 1):
  python -m src.measurement.meridian_mmm [client] revenue --prior    the prior checks only (no data seen), about 30 s
  python -m src.measurement.meridian_mmm [client] revenue --quick    a short test run: errors, time, memory; saves nothing
  python -m src.measurement.meridian_mmm [client] revenue --leakage  do the hidden weeks stay hidden? (two quick runs)
  python -m src.measurement.meridian_mmm [client] revenue --full     the full run, saved only if every frozen rule passes
                                                                     (--long: the long run; --uncalibrated: the twin)
  python -m src.measurement.meridian_mmm [client] revenue --shapes   sensitivity: Model 3's curve-shape rule (never saved)
"""

import json
import subprocess
import sys
import time

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import PROJECT_ROOT, client_from_command_line, client_paths
from src.core.profiles import channel_type, load_profile
from src.core.tables import load_table
from src.measurement.common import CALIBRATE_ON, MROI_RECENT_WEEKS, check_convergence
from src.measurement.prepare import build_inputs, to_weekly

MODEL = "meridian_mmm"
PRIORS_FILE = PROJECT_ROOT / "config" / "priors" / "meridian.json"
FIT_SCRIPT = PROJECT_ROOT / "src" / "measurement" / "meridian_fit.py"
PROMOTION_COLUMNS = ("promotion_discount",)          # business-set: a non-media treatment, not a control


def available():
    """Is Meridian's own environment set up on this computer?"""
    return any((PROJECT_ROOT / ".venv-meridian" / sub).exists() for sub in ("Scripts/python.exe", "bin/python"))


def meridian_python():
    """The Python of the separate Meridian environment, or a plain message on how to create it."""
    for path in (PROJECT_ROOT / ".venv-meridian" / "Scripts" / "python.exe", PROJECT_ROOT / ".venv-meridian" / "bin" / "python"):
        if path.exists():
            return path
    raise UserError("Meridian runs in its own environment, which isn't set up on this computer yet. From the project folder run:\n"
                    "    python -m venv .venv-meridian      (with Python 3.12)\n"
                    "    .venv-meridian\\Scripts\\python.exe -m pip install -r requirements-meridian.txt\n"
                    "(about 10 minutes and 2.4 GB). Or run Meridian in Google Colab.")


def load_priors():
    return json.loads(PRIORS_FILE.read_text())


def model_name(calibrated=True):
    return MODEL if calibrated else f"{MODEL}_uncalibrated"


def lift_test_priors(client, target, campaigns, weeks, extra_log_sd=0.0):
    """Each holdout test the Bayesian models learn from (common.CALIBRATE_ON), as Meridian wants it: the campaign's
    ROI prior becomes LogNormal(ln(measured ROI), relative standard error) over the test's own full weeks.
    A budget-change test can't be used by Meridian 2.3 (it calibrates ROI only), so it is left out."""
    try:
        tests = load_table(client, "lift_tests")
    except FileNotFoundError:
        return []
    out = []
    weeks = pd.DatetimeIndex(weeks)
    for _, t in tests.iterrows():
        if (t["test_id"] not in CALIBRATE_ON or t["target"] != target or t["campaign"] not in campaigns
                or str(t.get("test_type", "")).strip().lower() != "holdout"):
            continue
        inside = weeks[(weeks >= t["start_date"]) & (weeks + pd.Timedelta(days=6) <= t["end_date"])]
        if not len(inside) or not t["spend_in_test"] > 0 or not t["incremental_result"] > 0:
            continue
        sd = float(np.hypot(t["standard_error"] / t["incremental_result"], extra_log_sd))
        out.append({"test_id": t["test_id"], "campaign": t["campaign"],
                    "measured_roi": float(t["incremental_result"] / t["spend_in_test"]),
                    "mu": float(np.log(t["incremental_result"] / t["spend_in_test"])), "sigma": sd,
                    "first_week": f"{inside[0]:%Y-%m-%d}", "last_week": f"{inside[-1]:%Y-%m-%d}"})
    return out


def write_job(client, target=None, mode="quick", calibrated=True, target_accept=None, scramble_hidden=False,
              shape_rule=False):
    """Prepare the job folder Meridian's own script reads. Returns (folder, job, inputs).
    scramble_hidden: the leakage test only: the hidden weeks' revenue is replaced by random numbers.
    shape_rule: the frozen sensitivity run only (never saved): Model 3's channel-type curve-shape preference
    (a LogNormal slope per campaign from its shape group) instead of Meridian's fixed slope of 1."""
    inputs = to_weekly(build_inputs(client, target))
    target = inputs["target"]
    if target != "revenue":
        raise UserError("Meridian runs on revenue only for now (owner's decision 2026-12-18): for orders it would replace "
                        "our starting guess for each channel's return with its own, so the models wouldn't be comparable.")
    priors = load_priors()
    profile = load_profile(client)
    campaigns = list(inputs["spend"].columns)
    controls = [c for c in inputs["controls"].columns if c not in PROMOTION_COLUMNS]
    promotions = [c for c in PROMOTION_COLUMNS if c in inputs["controls"] and inputs["controls"][c].std() > 0]
    weeks = list(inputs["spend"].index)
    h = inputs["holdout_periods"]
    has_tv = any(channel_type(c, inputs["platform_of"].get(c, ""), profile) == "tv" for c in campaigns)
    a = priors["adstock_weekly"]
    tests = lift_test_priors(client, target, campaigns, weeks, priors["lift_tests"]["extra_log_sd"]) if calibrated else []
    name = model_name(calibrated)
    job = {"name": name, "client": client, "target": target, "mode": mode, "data_version": inputs["data_version"],
           "campaigns": campaigns, "controls": controls, "promotions": promotions,
           "train_weeks": [f"{w:%Y-%m-%d}" for w in weeks[:len(weeks) - h]],
           "recent_weeks": [f"{w:%Y-%m-%d}" for w in weeks[-MROI_RECENT_WEEKS:]],
           "holdout_first_week": f"{weeks[-h]:%Y-%m-%d}", "holdout_last_week": f"{weeks[-1]:%Y-%m-%d}",
           "max_lag": a["max_lag_tv"] if has_tv else a["max_lag"],
           "lift_tests": tests, "calibrated_on": ",".join(t["test_id"] for t in tests),
           "target_accept": target_accept or priors["runs"]["target_accept"], "seed": priors["runs"]["seed"],
           "priors": priors}
    if shape_rule:
        from src.core.profiles import shape_group
        slope = profile["model3_priors"]["hill_slope"]
        groups = [shape_group(c, inputs["platform_of"].get(c, ""), profile) for c in campaigns]
        job["slope_prior"] = [{"group": g, "median": slope[g]["median"], "sigma": slope[g]["sigma"]} for g in groups]
    table = inputs["spend"].add_prefix("spend__")
    table = table.join(inputs["controls"][controls].add_prefix("ctrl__"))
    table = table.join(inputs["controls"][promotions].add_prefix("promo__"))
    table["y"] = np.asarray(inputs["y"], dtype=float)
    if scramble_hidden:
        rng = np.random.default_rng(LEAKAGE_SEED)
        train_y = table["y"].iloc[:-h]
        table.iloc[-h:, table.columns.get_loc("y")] = rng.uniform(train_y.min(), train_y.max(), h)
    table.index.name = "date"
    suffix = ("_leakage" if scramble_hidden else "") + ("_shapes" if shape_rule else "")
    folder = client_paths(client)["root"] / "models" / f"{name}_{target}_{mode}{suffix}"
    folder.mkdir(parents=True, exist_ok=True)
    table.to_csv(folder / "input.csv")
    (folder / "job.json").write_text(json.dumps(job, indent=2))
    (folder / "report.json").unlink(missing_ok=True)                  # never read an old answer by mistake
    return folder, job, inputs


def run_job(folder):
    """Start Meridian's own script in its environment and return its report."""
    started = time.time()
    run = subprocess.run([str(meridian_python()), str(FIT_SCRIPT), str(folder)], capture_output=True, text=True)
    report = folder / "report.json"
    if run.returncode != 0 or not report.exists():
        tail = "\n".join((run.stderr or run.stdout).strip().splitlines()[-15:])
        raise RuntimeError(f"Meridian's fit stopped with an error (details below).\n{tail}")
    out = json.loads(report.read_text())
    out["wall_seconds"] = round(time.time() - started, 1)
    return out


# ---------------------------------------------------------------
# Reading the fit back, and rebuilding the media effect ourselves
# ---------------------------------------------------------------

LEAKAGE_SEED = 20261219
LEAKAGE_LIMIT = 0.005        # pre-registered (design review decision 7): hidden-week predictions move < 0.5%
REBUILD_TOLERANCE = 1e-6     # our media effect must match Meridian's own to one part in a million


def load_draws(folder):
    """The per-draw arrays meridian_fit.py exported (see export_draws there)."""
    path = folder / "draws.npz"
    if not path.exists():
        raise RuntimeError(f"Meridian's draws are missing ({path}); run the fit first.")
    with np.load(path) as d:
        return {k: d[k] for k in d.files}


def media_effect(draws, spend):
    """Each campaign's weekly revenue effect, per posterior draw (draws x weeks x campaigns), computed the way
    Meridian does: spend / Meridian's scale -> normalised geometric carry-over over max_lag+1 weeks (no spend
    before the first week) -> Hill curve -> effect size -> back to dollars. `spend` is weeks x campaigns.
    Verified to reproduce Meridian's own Analyzer.incremental_outcome (check_rebuild)."""
    x = np.asarray(spend, dtype=float) / draws["media_scale"]
    lag = int(draws["max_lag"])
    weeks = x.shape[0]
    w = draws["alpha_m"][:, None, :] ** np.arange(lag + 1)[None, :, None]        # draws x lag x campaigns
    w = w / w.sum(axis=1, keepdims=True)
    padded = np.vstack([np.zeros((lag, x.shape[1])), x])
    carried = sum(w[:, l, None, :] * padded[None, lag - l:lag - l + weeks, :] for l in range(lag + 1))
    slope, ec = draws["slope_m"][:, None, :], draws["ec_m"][:, None, :]
    hill = carried ** slope / (carried ** slope + ec ** slope)
    return draws["beta_gm"][:, 0, None, :] * hill * float(draws["kpi_stdev"]) * float(draws["population"][0])


def check_rebuild(draws, spend):
    """Stop (never save) if our rebuild drifts from Meridian's own numbers, e.g. after a Meridian upgrade."""
    ours, theirs = media_effect(draws, spend), draws["media_effect"]
    worst = float(np.max(np.abs(ours - theirs) / np.maximum(np.abs(theirs), 1.0)))
    if worst > REBUILD_TOLERANCE:
        raise RuntimeError(f"TrueMix's rebuild of Meridian's media effect is off by up to {worst:.1e} (allowed "
                           f"{REBUILD_TOLERANCE:.0e}). Meridian's maths may have changed; results not saved.")
    return worst


# ---------------------------------------------------------------
# Results tables (the same five contracts as every model)
# ---------------------------------------------------------------

def _spread(values, axis=0):
    return np.median(values, axis), np.percentile(values, 5, axis), np.percentile(values, 95, axis)


def _prior_view(draws):
    """The starting guesses' curve settings in the same shape as the posterior ones, for media_effect."""
    return {**draws, **{k: draws[f"prior_{k}"] for k in ("alpha_m", "ec_m", "slope_m", "beta_gm")}}


def derived_rois(draws, spend, train):
    """Average ROI on the training weeks and next-dollar ROI (+10% over the last 13 weeks of ALL the data,
    like every model; common.marginal_roi_by_simulation), one value per draw: two arrays, draws x campaigns.
    Both come from TrueMix's own rebuild of the media effect, checked against Meridian's after every fit."""
    from src.measurement.common import marginal_roi_by_simulation
    effect = media_effect(draws, spend)
    roi = effect[:, train, :].sum(axis=1) / spend[train].sum().to_numpy()
    predict = lambda table: media_effect(draws, table).sum(axis=2)
    mroi = np.column_stack([np.broadcast_to(marginal_roi_by_simulation(predict, spend, c, grain="weekly"), len(roi))
                            for c in spend.columns])
    return roi, mroi


def convergence(report, draws, spend, train):
    """The numbers the frozen rules check: the sampler's own, plus the derived ROIs'. No BFMI (not available)."""
    from src.measurement.common import derived_convergence
    d = report["diagnostics"]
    out = {"rhat_max": d["rhat_max"], "ess_bulk_min": d["ess_bulk_min"], "ess_tail_min": d["ess_tail_min"],
           "divergences": d["divergences"], "max_treedepth_share": d["max_steps_share"]}
    out.update(derived_convergence(*derived_rois(draws, spend, train), d["chains_used"]))
    return out


def results_tables(job, inputs, draws):
    """Meridian's results, curves, predictions and revenue split, from every posterior draw.
    ROIs use the training weeks (what the model learned from); predictions and the split cover all weeks.
    Returns the four tables and the weekly prediction."""
    from src.measurement.common import decomposition_table, per_day, predictions_table, recent_periods
    name, campaigns = job["name"], job["campaigns"]
    spend = inputs["spend"][campaigns]
    n, h = len(spend), inputs["holdout_periods"]
    train = np.arange(n) < n - h
    roi, mroi = derived_rois(draws, spend, train)
    prior_roi = draws["prior_roi"]
    _, prior_mroi = derived_rois(_prior_view(draws), spend, train)
    level = spend.iloc[-recent_periods("weekly"):].mean()
    effect = media_effect(draws, spend)                                        # draws x weeks x campaigns
    # "How much the data taught us" is measured against the DEFAULT ROI prior for every campaign, like Model 3.
    # Meridian puts a lift test INTO a calibrated campaign's prior, so that campaign's own prior draws would
    # make the ratio mean "beyond the test" instead (stats review 2026-12-20 #1): use the default's 90% width.
    tested = {t["campaign"] for t in job["lift_tests"]}
    default_width = 2 * 1.645 * float(job["priors"]["roi"]["sigma"])          # log scale, 90%
    scale, stdev, pop = draws["media_scale"], float(draws["kpi_stdev"]), float(draws["population"][0])
    results, curves = [], []
    for i, c in enumerate(campaigns):
        r_mid, r_lo, r_hi = _spread(roi[:, i])
        m_mid, m_lo, m_hi = _spread(mroi[:, i])
        p_mid, p_lo, p_hi = _spread(prior_roi[:, i])
        q_mid, q_lo, q_hi = _spread(prior_mroi[:, i])
        slope, ec = draws["slope_m"][:, i], draws["ec_m"][:, i]
        avg = spend[c][train].mean()
        results.append({
            "model": name, "campaign": c, "platform": inputs["platform_of"].get(c, ""), "target": inputs["target"],
            "spend": round(float(spend[c][train].sum()), 2),
            "roi": r_mid, "roi_low": r_lo, "roi_high": r_hi, "mroi": m_mid, "mroi_low": m_lo, "mroi_high": m_hi,
            "mroi_spend_level": round(float(per_day(level[c], "weekly")), 2),
            "contribution": float(np.median(effect[:, train, i].sum(axis=1))),
            "adstock_decay": float(np.median(draws["alpha_m"][:, i])),
            "saturation": f"hill(slope={np.median(slope):.2f}, half={np.median(ec) * scale[i] / avg:.2f}x avg)",
            "range_type": "90% credible interval",
            "prior_roi": p_mid, "prior_roi_low": p_lo, "prior_roi_high": p_hi,
            "prior_mroi": q_mid, "prior_mroi_low": q_lo, "prior_mroi_high": q_hi,
            # How much the data taught us, on a log scale (ROIs are ratios): 1 = learned nothing.
            "posterior_to_prior_width": (np.log(r_hi) - np.log(r_lo))
                                        / (default_width if c in tested else np.log(p_hi) - np.log(p_lo))})
        # Response curve per DAY, like every model: s a day = 7s a week, steady state (carry-over sums to 1).
        for s_day in np.linspace(0, spend[c].max() / 7, 21):
            x = 7 * s_day / scale[i]
            weekly = draws["beta_gm"][:, 0, i] * x ** slope / (x ** slope + ec ** slope) * stdev * pop
            mid, lo, hi = _spread(per_day(weekly, "weekly"))
            curves.append({"model": name, "target": inputs["target"], "campaign": c, "spend": round(float(s_day), 2),
                           "contribution": mid, "contribution_low": lo, "contribution_high": hi})
    # Predictions are Meridian's own expected revenue; the split takes the campaigns from our verified rebuild,
    # promotions from Meridian, and the baseline as what's left, so the parts add up to the prediction.
    predicted = draws["expected"].mean(axis=0)
    parts = {c: effect[:, :, i].mean(axis=0) for i, c in enumerate(campaigns)}
    if "promotion_effect" in draws:
        parts["promotions"] = draws["promotion_effect"].mean(axis=0)
    parts["baseline"] = predicted - sum(parts.values())
    return (pd.DataFrame(results), pd.DataFrame(curves), predictions_table(name, inputs, predicted),
            decomposition_table(name, inputs, parts), predicted)


def lift_test_check(job, draws, spend):
    """The model's own return per $1 over each lift test's weeks, next to what the test measured (a check)."""
    weeks = pd.DatetimeIndex(spend.index)
    effect = media_effect(draws, spend)
    lines = []
    for t in job["lift_tests"]:
        i = job["campaigns"].index(t["campaign"])
        inside = (weeks >= t["first_week"]) & (weeks <= t["last_week"])
        mid, lo, hi = _spread(effect[:, inside, i].sum(axis=1) / spend[t["campaign"]][inside].sum())
        lines.append(f"{t['test_id']} {t['campaign']}: test measured {t['measured_roi']:.2f} per $1; the model says "
                     f"{mid:.2f} ({lo:.2f} to {hi:.2f}) over the same weeks")
    return lines


def run_with_rules(client, target=None, run="full", calibrated=True, say=print):
    """Fit, then apply the frozen rules with the approved retries for divergences only: target acceptance
    0.9 -> 0.95 -> the long adaptation (2,000 steps) at 0.95 -> refuse (owner's call, 2026-12-18).
    Returns (folder, job, inputs, report, draws, convergence numbers, failed rules)."""
    runs = load_priors()["runs"]
    ladder = [(run, runs["target_accept"]), (run, runs["retry_target_accept"])]
    if run != "long":
        ladder.append(("long", runs["retry_target_accept"]))
    for step, (mode, accept) in enumerate(ladder):
        folder, job, inputs = write_job(client, target, mode=mode, calibrated=calibrated, target_accept=accept)
        r = runs[mode]
        say(f"  sampling ({r['n_chains']} chains x {r['n_keep']} draws after {r['n_adapt']} adaptation and "
            f"{r['n_burnin']} burn-in steps, target acceptance {accept})...")
        report = run_job(folder)
        say(f"  done in {report['wall_seconds'] / 60:.1f} min; peak memory {report.get('peak_memory_mb') or '?'} MB")
        draws = load_draws(folder)
        check_rebuild(draws, inputs["spend"][job["campaigns"]])
        train = np.arange(len(inputs["spend"])) < len(inputs["spend"]) - inputs["holdout_periods"]
        d = convergence(report, draws, inputs["spend"][job["campaigns"]], train)
        if d["divergences"] == 0 or step == len(ladder) - 1:
            break
        nxt = ladder[step + 1]
        say(f"  {d['divergences']} divergence(s): retrying with target acceptance {nxt[1]}"
            + (" and the long adaptation" if nxt[0] == "long" and mode != "long" else "") + " (allowed by the frozen plan)")
    return folder, job, inputs, report, draws, d, check_convergence(d)


def save_results(job, inputs, report, draws, d):
    """Save Meridian's five tables through the same contracts as Models 1-3. Returns (results, fit row)."""
    from src.measurement.common import fit_summary, save_model_outputs
    results, curves, predictions, decomposition, predicted = results_tables(job, inputs, draws)
    y = np.asarray(inputs["y"], dtype=float)
    train = np.arange(len(y)) < len(y) - inputs["holdout_periods"]
    hidden_error = float(np.mean(np.abs(predicted[~train] - y[~train]) / y[~train]))
    r2 = float(1 - ((y[train] - predicted[train]) ** 2).sum() / ((y[train] - y[train].mean()) ** 2).sum())
    diag = report["diagnostics"]
    fit_row = fit_summary(job["name"], inputs, hidden_error, r2, calibrated_on=job["calibrated_on"], grain="weekly",
                          seed=job["seed"], target_accept=job["target_accept"], run=job["mode"],
                          chains=diag["chains_used"], draws_per_chain=diag["draws_kept"],
                          runtime_min=round(report["wall_seconds"] / 60, 2), peak_memory_mb=report.get("peak_memory_mb"),
                          bfmi_note="not available in Meridian (no energy statistic saved)",
                          library_version=f"google-meridian {report['meridian_version']}",
                          **{k: round(float(v), 4) for k, v in d.items()})
    save_model_outputs(inputs["client"], results, curves, fit_row, predictions, decomposition)
    save_lift_test_predictions(job, inputs, draws)
    return results, fit_row


def save_lift_test_predictions(job, inputs, draws):
    """What each holdout lift test should measure, per posterior draw (common.lift_test_predictions)."""
    from src.measurement.common import lift_test_predictions
    spend = inputs["spend"]

    def effect(c, x):
        table = spend.copy()
        table[c] = x
        return media_effect(draws, table)[:, :, list(spend.columns).index(c)]
    return lift_test_predictions(inputs["client"], job["name"], inputs, effect)


def run_length(client):
    """Same rule as Model 3: real clients get the long run unless settings.json says "model3_run": "standard"."""
    from src.core.profiles import model3_run
    return "long" if model3_run(client) == "long" else "full"


def fit_and_save(client, target=None, calibrated=True, say=print):
    """A full run, saved only if every frozen rule passes. Used by the one-button refresh.
    Returns the list of failed rules ([] = saved)."""
    *_, job, inputs, report, draws, d, fails = run_with_rules(client, target, run_length(client), calibrated, say)
    if not fails:
        save_results(job, inputs, report, draws, d)
    return fails


def leakage_test(client, target=None, say=print):
    """Pre-registered (design review decision 7): Meridian scales revenue using every week, hidden ones included.
    Replace the hidden weeks' revenue with random numbers, refit (quick settings, same seed) and check that the
    model's predicted total for the hidden weeks moves by less than 0.5%. Returns the relative change."""
    totals = []
    for scramble in (False, True):
        folder, job, inputs = write_job(client, target, mode="quick", scramble_hidden=scramble)
        run_job(folder)
        expected = load_draws(folder)["expected"].mean(axis=0)              # mean prediction per week
        totals.append(expected[-inputs["holdout_periods"]:].sum())
    change = abs(totals[1] - totals[0]) / totals[0]
    say(f"Leakage test: predicted revenue for the {inputs['holdout_periods']} hidden weeks is ${totals[0]:,.0f} with the "
        f"real hidden revenue and ${totals[1]:,.0f} with random numbers in its place: a {change:.2%} change "
        f"(limit {LEAKAGE_LIMIT:.1%}) -> {'PASSED' if change < LEAKAGE_LIMIT else 'FAILED'}.")
    return change


def print_prior_checks(report, say=print):
    p = report["prior_checks"]
    say("Prior checks (the starting guesses alone, before seeing any data):")
    for c, r in p["roi"].items():
        say(f"  {c:<20} return per $1: median {r['median']:.2f}, 90% range {r['5%']:.2f} to {r['95%']:.2f}")
    s, w = p["ads_share"], p["weekly_revenue_x_best_week"]
    say(f"  Ads' share of revenue: median {s['median']:.0%}, 90% range {s['5%']:.0%} to {s['95%']:.0%}  (aim: roughly 10-80%)")
    say(f"  Simulated weekly revenue: 90% range {w['5%']:.2f}x to {w['95%']:.2f}x the best week  (aim: about 0-3x)")


def print_run(report, say=print):
    d = report["diagnostics"]
    say(f"Sampler ({report['mode']} run, target acceptance {report['target_accept']}): "
        f"{d['chains_used']} chains x {d['draws_kept']} draws kept (asked {d['chains_asked']} x {d['draws_asked']})")
    say(f"  R-hat max {d['rhat_max']:.3f} | ESS bulk min {d['ess_bulk_min']:.0f}, tail min {d['ess_tail_min']:.0f} | "
        f"divergences {d['divergences']} | at max tree depth {d['max_steps_share']:.1%} | BFMI {d['bfmi']}")
    own = report["meridian_own_numbers"]
    say(f"  Meridian's own hidden-weeks error: {own['hidden_weeks_error']:.1%} (a check; the comparison uses our own score)")
    say("  Meridian's own return per $1 on the training weeks (a check, not saved):")
    for c, r in own["roi"].items():
        say(f"    {c:<20} {r['median']:.2f} ({r['5%']:.2f} to {r['95%']:.2f})")


def shape_sensitivity(client, target=None, calibrated=True, say=print):
    """Frozen sensitivity run (design review decision, Option B): Meridian with Model 3's channel-type
    curve-shape preference. Full-run settings, same rules; printed next to the saved run, NEVER saved."""
    runs = load_priors()["runs"]
    folder, job, inputs = write_job(client, target, mode="full", calibrated=calibrated, shape_rule=True)
    say(f"Meridian shape-rule sensitivity ({model_name(calibrated)}): slope groups "
        + ", ".join(f"{c}={p['group']}" for c, p in zip(job["campaigns"], job["slope_prior"])))
    report = run_job(folder)
    draws = load_draws(folder)
    spend = inputs["spend"][job["campaigns"]]
    check_rebuild(draws, spend)
    train = np.arange(len(spend)) < len(spend) - inputs["holdout_periods"]
    d = convergence(report, draws, spend, train)
    fails = check_convergence(d)
    say(f"  sampled in {report['wall_seconds'] / 60:.1f} min; convergence: " + ("ALL PASS" if not fails else "; ".join(fails)))
    results, *_ = results_tables(job, inputs, draws)
    saved = load_table(client, "model_results")
    saved = saved[(saved["model"] == job["name"]) & (saved["target"] == inputs["target"])].set_index("campaign")
    table = results.set_index("campaign")[["roi", "mroi", "mroi_low", "mroi_high"]].join(
        saved[["roi", "mroi"]].rename(columns={"roi": "roi_saved", "mroi": "mroi_saved"}))
    table["mroi_change"] = table["mroi"] / table["mroi_saved"] - 1
    say("  With the shape rule vs the saved run (slope fixed at 1):")
    say(table.round(2).to_string())
    say("  Sensitivity check only: nothing was saved.")
    return table, fails


def print_results(results, fit_row=None, say=print):
    cols = ["campaign", "roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high", "prior_roi", "posterior_to_prior_width"]
    say(results[cols].round(2).to_string(index=False))


def main():
    client = client_from_command_line()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    target = args[1] if len(args) > 1 else None
    if "--leakage" in flags:
        leakage_test(client, target)
        return
    calibrated = "--uncalibrated" not in flags
    if "--shapes" in flags:
        shape_sensitivity(client, target, calibrated)
        return
    if "--full" in flags or "--long" in flags:
        run = "long" if "--long" in flags else run_length(client)
        print(f"Meridian ({model_name(calibrated)}), {run} run on {client}")
        folder, job, inputs, report, draws, d, fails = run_with_rules(client, target, run, calibrated)
        print(f"  learning from lift tests: {job['calibrated_on'] or 'none'}")
        print_run(report)
        print("Convergence checks (frozen rules): " + ("ALL PASS" if not fails else f"{len(fails)} FAILED"))
        for k, v in d.items():
            print(f"  {k:22s} {v:,.4f}" if isinstance(v, float) else f"  {k:22s} {v}")
        for line in lift_test_check(job, draws, inputs["spend"][job["campaigns"]]):
            print("  " + line)
        if fails:
            raise UserError("Meridian's full run did not pass the convergence checks, so its results were NOT saved:\n  - "
                            + "\n  - ".join(fails))
        results, fit_row = save_results(job, inputs, report, draws, d)
        print(f"\nSaved as '{job['name']}' (hidden-weeks error {fit_row['holdout_mape'][0]:.1%}, weekly, R-squared "
              f"{fit_row['r2'][0]:.3f}). Posterior kept locally in {folder.name}.")
        print_results(results)
        return
    mode = "prior" if "--prior" in flags else "quick"
    folder, job, inputs = write_job(client, target, mode=mode, calibrated=calibrated)
    print(f"Meridian ({model_name(calibrated)}), {mode} run on {client}: {len(job['campaigns'])} campaigns, "
          f"{len(job['train_weeks'])} training weeks + {inputs['holdout_periods']} hidden, "
          f"learning from lift tests: {job['calibrated_on'] or 'none'}")
    report = run_job(folder)
    print_prior_checks(report)
    if mode != "prior":
        print_run(report)
        draws = load_draws(folder)
        spend = inputs["spend"][job["campaigns"]]
        print(f"  TrueMix's own rebuild of the media effect matches Meridian's: largest difference "
              f"{check_rebuild(draws, spend):.0e}")
        for line in lift_test_check(job, draws, spend):
            print("  " + line)
        results, *_ = results_tables(job, inputs, draws)
        print("Results tables (quick run, NOT saved):")
        print_results(results)
    mem = report.get("peak_memory_mb")
    print(f"Time: {report['wall_seconds']:.0f} s in all (sampling {report.get('sample_seconds', 0):.0f} s); "
          f"peak memory {mem if mem is not None else '?'} MB. Nothing was saved as results ({mode} run).")


if __name__ == "__main__":
    main()
