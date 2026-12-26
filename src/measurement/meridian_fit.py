"""
meridian_fit.py: fits Google Meridian (Model 4). Runs ONLY inside the separate .venv-meridian environment.

Why separate: Meridian 2.3.0 needs older pandas / numpy / arviz than the rest of TrueMix (see
requirements-meridian.txt). So this file imports nothing from the project: it reads a "job" folder
written by src/measurement/meridian_mmm.py (main environment) and writes its answers back as files.
That is the project's own rule: modules hand off through files, not in-memory calls.

Job folder (clients/<client>/models/<job>/):
  in:   input.csv   one row per week: date, spend__<campaign>, ctrl__<control>, promo__<column>, y
        job.json    campaigns, controls, holdout weeks, lift-test priors, the frozen priors, run settings
  out:  report.json timing, memory, prior checks, convergence diagnostics, Meridian's own numbers (checks only)
        draws.npz   per-draw arrays TrueMix needs (curve settings, scalings, effects, prior guesses)
        posterior.nc the fitted model's draws (git-ignored)

Run (normally started by meridian_mmm.py):  .venv-meridian\\Scripts\\python.exe src\\measurement\\meridian_fit.py <job folder>
"""

import json
import os
import sys
import time
import warnings
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")       # keep TensorFlow's start-up chatter out of the way
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

# Draws from the priors alone (2,000 since 2026-12-20, stats review #1: 500 left about +/-8% noise in the widths).
PRIOR_DRAWS = 2000


def _peak_memory_mb():
    try:
        import psutil
        info = psutil.Process().memory_info()
        return round(getattr(info, "peak_wset", info.rss) / 1e6)        # Windows keeps the peak; elsewhere: current
    except Exception:
        return None


def _quantiles(a, axis=0):
    a = np.asarray(a, dtype=float)
    return np.median(a, axis), np.percentile(a, 5, axis), np.percentile(a, 95, axis)


def build(job, df):
    """The Meridian model exactly as the frozen design says (config/priors/meridian.json)."""
    import logging
    logging.getLogger("absl").setLevel(logging.ERROR)
    from meridian import backend, constants
    from meridian.data import data_frame_input_data_builder as dfb
    from meridian.data.time_coordinates import DateRange
    from meridian.model import model, prior_distribution, spec
    from meridian.model.calibration_spec import CalibrationSpec, ChannelCalibrationSpec
    tfd = backend.tfd
    p = job["priors"]
    campaigns = job["campaigns"]
    spend_cols = [f"spend__{c}" for c in campaigns]
    builder = (dfb.DataFrameInputDataBuilder(kpi_type="revenue")
               .with_kpi(df, kpi_col="y")
               .with_media(df, media_cols=spend_cols, media_spend_cols=spend_cols, media_channels=campaigns))
    if job["controls"]:
        builder = builder.with_controls(df, control_cols=[f"ctrl__{c}" for c in job["controls"]])
    if job["promotions"]:
        builder = builder.with_non_media_treatments(df, non_media_treatment_cols=[f"promo__{c}" for c in job["promotions"]])
    data = builder.build()

    f = np.float64
    mu = np.full(len(campaigns), p["roi"]["mu"], dtype=f)
    sigma = np.full(len(campaigns), p["roi"]["sigma"], dtype=f)
    channel_specs = []
    for t in job["lift_tests"]:                                # one ROI prior per tested campaign, over the test's weeks
        i = campaigns.index(t["campaign"])
        mu[i], sigma[i] = t["mu"], t["sigma"]
        channel_specs.append(ChannelCalibrationSpec([t["campaign"]], [DateRange(t["first_week"], t["last_week"])]))
    a = p["adstock_weekly"]
    priors = dict(roi_m=tfd.LogNormal(mu, sigma, name=constants.ROI_M),
                  alpha_m=tfd.Beta(f(a["alpha"]), f(a["beta"]), name=constants.ALPHA_M))
    cn = p.get("controls_and_noise", {})
    if cn.get("controls_sigma") is not None:          # only if set after the prior check (frozen-rule change)
        priors["gamma_c"] = tfd.Normal(f(0.0), f(cn["controls_sigma"]), name=constants.GAMMA_C)
    if cn.get("noise_sigma") is not None:
        priors["sigma"] = tfd.HalfNormal(f(cn["noise_sigma"]), name=constants.SIGMA)
    if job.get("slope_prior"):                         # sensitivity run only: Model 3's channel-type shape rule
        sp = job["slope_prior"]
        priors["slope_m"] = tfd.LogNormal(np.log(np.array([x["median"] for x in sp], dtype=f)),
                                          np.array([x["sigma"] for x in sp], dtype=f), name=constants.SLOPE_M)
    if job["promotions"]:
        pr = p["promotion"]
        priors["contribution_n"] = tfd.TruncatedNormal(loc=f(pr["loc"]), scale=f(pr["scale"]), low=f(pr["low"]),
                                                       high=f(pr["high"]), name=constants.CONTRIBUTION_N)
    kw = {}
    if channel_specs:
        kw["roi_calibration"] = CalibrationSpec(channel_specs)
    if job["promotions"]:
        kw["non_media_baseline_values"] = {f"promo__{c}": 0.0 for c in job["promotions"]}
    model_spec = spec.ModelSpec(
        prior=prior_distribution.PriorDistribution(**priors),
        max_lag=job["max_lag"], knots=p["baseline"]["knots"],
        allows_negative_aggregate_baseline=p["baseline"]["allows_negative_aggregate_baseline"],
        holdout=spec.HoldoutSpec([DateRange(job["holdout_first_week"], job["holdout_last_week"])]), **kw)
    return model.Meridian(input_data=data, model_spec=model_spec)


def built_priors(mm):
    """The starting guesses exactly as Meridian built them, reported back so a test can compare them with the
    frozen ones (guards against a setting silently ignored, the PyMC-Marketing bug of 2026-12-12)."""
    out = {}
    prior = mm.model_spec.prior
    for name in ("roi_m", "alpha_m", "gamma_c", "sigma", "contribution_n", "slope_m"):
        dist = getattr(prior, name)
        params = {}
        for key, value in dist.parameters.items():
            try:
                params[key] = np.asarray(value, dtype=float).tolist()
            except (TypeError, ValueError):
                continue
        out[name] = {"type": type(dist).__name__, **params}
    out["max_lag"], out["knots"] = mm.model_spec.max_lag, mm.model_spec.knots
    return out


def prior_checks(mm, job, df, n_draws):
    """The frozen checks on the priors alone (no data seen): ROI per campaign, ads' share of revenue and
    simulated weekly revenue (with noise) relative to the best training week."""
    from meridian.analysis import analyzer
    mm.sample_prior(n_draws, seed=job["seed"])
    A = analyzer.Analyzer(model_context=mm.model_context, inference_data=mm.inference_data)
    train = job["train_weeks"]
    roi = np.asarray(A.roi(use_posterior=False, selected_times=train)).reshape(-1, len(job["campaigns"]))
    ads = np.asarray(A.incremental_outcome(use_posterior=False, selected_times=train,
                                           include_non_paid_channels=False)).reshape(-1, len(job["campaigns"])).sum(1)
    weekly = np.asarray(A.expected_outcome(use_posterior=False, aggregate_times=False)).reshape(n_draws, -1)
    noise = np.asarray(mm.inference_data.prior["sigma"]).reshape(-1)[:n_draws]
    stdev = float(np.asarray(mm.kpi_transformer.population_scaled_stdev).reshape(-1)[0])
    rng = np.random.default_rng(job["seed"])
    weekly = weekly + rng.normal(size=weekly.shape) * noise[:, None] * stdev
    is_train = np.isin(job["all_weeks"], train)
    total = weekly[:, is_train].sum(1)
    best = float(df.loc[is_train, "y"].max())
    med, lo, hi = _quantiles(roi)
    return {
        "roi": {c: {"median": med[i], "5%": lo[i], "95%": hi[i]} for i, c in enumerate(job["campaigns"])},
        "ads_share": dict(zip(("median", "5%", "95%"), _quantiles(ads / total))),
        "weekly_revenue_x_best_week": dict(zip(("median", "5%", "95%"), _quantiles(weekly[:, is_train].ravel() / best))),
    }


def diagnostics(mm, run):
    """Convergence numbers for the frozen rules, and the sampler settings read back from the draws."""
    import arviz as az
    post, stats = mm.inference_data.posterior, mm.inference_data.sample_stats
    names = [v for v in ["roi_m", "alpha_m", "ec_m", "beta_m", "gamma_c", "contribution_n", "gamma_n", "sigma",
                         "knot_values"] if v in post]
    s = az.summary(mm.inference_data, var_names=names, kind="diagnostics")
    steps = np.asarray(stats["n_steps"]) if "n_steps" in stats else None
    return {
        "rhat_max": float(s["r_hat"].max()), "ess_bulk_min": float(s["ess_bulk"].min()),
        "ess_tail_min": float(s["ess_tail"].min()), "divergences": int(np.asarray(stats["diverging"]).sum()),
        "max_steps_share": None if steps is None else float((steps >= 1023).mean()),
        "bfmi": "not available (Meridian doesn't save the energy statistic)",
        "chains_used": int(post.sizes["chain"]), "draws_kept": int(post.sizes["draw"]),
        "chains_asked": run["n_chains"], "draws_asked": run["n_keep"],
    }


def meridian_own_numbers(mm, job, df):
    """Meridian's own ROI, next-dollar ROI and hidden-weeks error: printed as checks, never saved as results."""
    from meridian.analysis import analyzer
    A = analyzer.Analyzer(model_context=mm.model_context, inference_data=mm.inference_data)
    k = len(job["campaigns"])
    roi = np.asarray(A.roi(selected_times=job["train_weeks"])).reshape(-1, k)
    mroi = np.asarray(A.marginal_roi(incremental_increase=0.1, selected_times=job["recent_weeks"])).reshape(-1, k)
    fitted = np.asarray(A.expected_outcome(aggregate_times=False)).reshape(-1, len(df)).mean(0)
    hidden = ~np.isin(job["all_weeks"], job["train_weeks"])
    y = df["y"].to_numpy()
    out = {"hidden_weeks_error": float(np.mean(np.abs(fitted[hidden] - y[hidden]) / y[hidden]))}
    for name, arr in (("roi", roi), ("next_dollar_roi", mroi)):
        med, lo, hi = _quantiles(arr)
        out[name] = {c: {"median": med[i], "5%": lo[i], "95%": hi[i]} for i, c in enumerate(job["campaigns"])}
    return out


def export_draws(mm, job, folder):
    """What the main TrueMix environment needs, per posterior draw, as plain arrays (draws.npz):
      - the media curve settings (carry-over, half-point, slope, effect size) and Meridian's own scalings, so TrueMix
        can rebuild each campaign's effect itself and replay history with more spend (next-dollar ROI);
      - Meridian's own numbers to check that rebuild against, and the parts TrueMix doesn't rebuild:
        each campaign's weekly effect, the promotions' effect, and the expected revenue per week;
      - the prior-only average ROI per campaign (for "how much the data taught us")."""
    from meridian.analysis import analyzer
    A = analyzer.Analyzer(model_context=mm.model_context, inference_data=mm.inference_data)
    post = mm.inference_data.posterior
    k = len(job["campaigns"])
    flat = lambda name: np.asarray(post[name]).reshape(-1, *np.asarray(post[name]).shape[2:])
    media = np.asarray(A.incremental_outcome(aggregate_times=False, include_non_paid_channels=False))
    media = media.reshape(-1, media.shape[-2], media.shape[-1])                     # draws x weeks x campaigns
    out = dict(
        alpha_m=flat("alpha_m"), ec_m=flat("ec_m"), slope_m=flat("slope_m"), beta_gm=flat("beta_gm"),
        media_scale=np.asarray(mm.media_tensors.media_transformer.scale_factors_gm).reshape(-1),
        kpi_stdev=np.float64(np.asarray(mm.kpi_transformer.population_scaled_stdev).reshape(-1)[0]),
        population=np.asarray(mm.input_data.population, dtype=float).reshape(-1),
        max_lag=np.int64(job["max_lag"]),
        media_effect=media,
        expected=np.asarray(A.expected_outcome(aggregate_times=False)).reshape(media.shape[0], -1),
        prior_roi=np.asarray(A.roi(use_posterior=False, selected_times=job["train_weeks"])).reshape(-1, k),
    )
    prior = mm.inference_data.prior                  # the starting guesses' curve settings, for the prior-only next $1
    for name in ("alpha_m", "ec_m", "slope_m", "beta_gm"):
        a = np.asarray(prior[name])
        out[f"prior_{name}"] = a.reshape(-1, *a.shape[2:])
    if job["promotions"]:
        both = np.asarray(A.incremental_outcome(aggregate_times=False, include_non_paid_channels=True))
        out["promotion_effect"] = both.reshape(media.shape[0], media.shape[1], -1)[:, :, k:].sum(-1)
    np.savez_compressed(folder / "draws.npz", **out)


def main(folder):
    folder = Path(folder)
    job = json.loads((folder / "job.json").read_text())
    df = pd.read_csv(folder / "input.csv")
    df["time"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    job["all_weeks"] = list(df["time"])
    started = time.time()
    mm = build(job, df)
    report = {"job": job["name"], "mode": job["mode"], "meridian_version": __import__("meridian").__version__}
    t0 = time.time()
    report["prior_checks"] = prior_checks(mm, job, df, job.get("prior_draws", PRIOR_DRAWS))
    report["prior_seconds"] = round(time.time() - t0, 1)
    report["built_priors"] = built_priors(mm)
    if job["mode"] != "prior":
        run = job["priors"]["runs"][job["mode"]]
        from immutabledict import immutabledict
        t0 = time.time()
        mm.sample_posterior(n_chains=run["n_chains"], n_adapt=run["n_adapt"], n_burnin=run["n_burnin"],
                            n_keep=run["n_keep"], seed=job["seed"],
                            dual_averaging_kwargs=immutabledict({"target_accept_prob": float(job["target_accept"])}))
        report["sample_seconds"] = round(time.time() - t0, 1)
        report["target_accept"] = job["target_accept"]
        report["diagnostics"] = diagnostics(mm, run)
        report["meridian_own_numbers"] = meridian_own_numbers(mm, job, df)
        export_draws(mm, job, folder)
        mm.inference_data.to_netcdf(str(folder / "posterior.nc"))
    report["total_seconds"] = round(time.time() - started, 1)
    report["peak_memory_mb"] = _peak_memory_mb()
    (folder / "report.json").write_text(json.dumps(report, indent=2, default=float))
    print(f"Meridian {job['mode']} run finished in {report['total_seconds']:.0f} s (report: {folder / 'report.json'})")


if __name__ == "__main__":
    main(sys.argv[1])
