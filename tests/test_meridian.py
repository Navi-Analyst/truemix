"""Model 4 (Google Meridian), main-environment side: the job it hands to Meridian follows the frozen design.
These tests never start Meridian itself (it lives in .venv-meridian), so they run in a second."""

import json

import numpy as np
import pandas as pd
import pytest

from src.core.errors import UserError
from src.measurement import meridian_mmm
from src.measurement.common import CALIBRATE_ON


def test_lift_test_becomes_the_campaigns_roi_prior_over_the_tests_own_weeks(demo_copy):
    folder, job, _ = meridian_mmm.write_job(demo_copy, "revenue", mode="prior")
    (t,) = job["lift_tests"]                                     # LT-001 only; LT-002 stays an independent check
    assert t["test_id"] == "LT-001" == CALIBRATE_ON[0] and t["campaign"] == "Search_Brand"
    assert t["measured_roi"] == pytest.approx(46770.15 / 13614.37)          # 3.435
    assert t["mu"] == pytest.approx(np.log(3.435), abs=1e-3)
    assert t["sigma"] == pytest.approx(5452.62 / 46770.15, abs=1e-4)        # 11.7%: relative standard error
    assert (t["first_week"], t["last_week"]) == ("2026-03-02", "2026-03-23")   # Monday-dated weeks inside the test
    assert job["calibrated_on"] == "LT-001"


def test_job_follows_the_frozen_design(demo_copy):
    folder, job, inputs = meridian_mmm.write_job(demo_copy, "revenue", mode="prior")
    frozen = json.loads(meridian_mmm.PRIORS_FILE.read_text())
    assert job["priors"] == frozen
    assert job["promotions"] == ["promotion_discount"] and "promotion_discount" not in job["controls"]
    assert job["max_lag"] == 3                                   # 4 weekly weights, as Model 3 (no TV in the demo)
    assert len(job["train_weeks"]) == 91 and job["holdout_first_week"] == "2026-08-24"
    assert job["recent_weeks"][-1] == job["holdout_last_week"]   # next-dollar window: last 13 weeks of ALL data
    table = pd.read_csv(folder / "input.csv")
    assert len(table) == 104 and table["y"].sum() == pytest.approx(float(np.sum(inputs["y"])))
    assert frozen["controls_and_noise"]["controls_sigma"] == 1.0 == frozen["controls_and_noise"]["noise_sigma"]


def test_uncalibrated_twin_learns_from_no_test(demo_copy):
    _, job, _ = meridian_mmm.write_job(demo_copy, "revenue", mode="prior", calibrated=False)
    assert job["name"] == "meridian_mmm_uncalibrated" and job["lift_tests"] == [] and job["calibrated_on"] == ""


def test_meridian_runs_on_revenue_only_for_now(demo_copy):
    with pytest.raises(UserError, match="revenue only"):
        meridian_mmm.write_job(demo_copy, "transactions", mode="prior")


def test_media_effect_rebuild_follows_meridians_formula():
    """No carry-over (decay 0), slope 1: effect = size x (spend/scale) / (spend/scale + half-point) x revenue scale."""
    spend = np.array([[100.0, 0.0], [300.0, 50.0], [0.0, 50.0]])
    draws = {"media_scale": np.array([100.0, 50.0]), "max_lag": np.int64(3), "alpha_m": np.array([[0.0, 0.0]]),
             "slope_m": np.array([[1.0, 1.0]]), "ec_m": np.array([[1.0, 2.0]]), "beta_gm": np.array([[[2.0, 3.0]]]),
             "kpi_stdev": np.float64(10.0), "population": np.array([1.0])}
    got = meridian_mmm.media_effect(draws, spend)[0]
    x = spend / [100.0, 50.0]
    assert np.allclose(got, [2.0, 3.0] * x / (x + [1.0, 2.0]) * 10.0)
    draws["alpha_m"] = np.array([[0.5, 0.5]])                    # with carry-over: weights 1, .5, .25, .125 normalised
    w = np.array([1, 0.5, 0.25, 0.125]) / 1.875
    carried = w[0] * x[2, 0] + w[1] * x[1, 0] + w[2] * x[0, 0]   # week 3, campaign 1 (nothing before week 1)
    assert meridian_mmm.media_effect(draws, spend)[0, 2, 0] == pytest.approx(2.0 * carried / (carried + 1.0) * 10.0)


@pytest.mark.skipif(not (meridian_mmm.PROJECT_ROOT / ".venv-meridian").exists(), reason="Meridian environment not installed")
def test_quick_run_builds_the_frozen_priors_and_our_rebuild_matches(demo_copy):
    """A real quick Meridian run (about a minute): the starting guesses Meridian built equal the frozen ones, the
    sampler used the settings we asked for, and our own media-effect rebuild matches Meridian's to 1e-6."""
    folder, job, _ = meridian_mmm.write_job(demo_copy, "revenue", mode="quick")
    report = meridian_mmm.run_job(folder)
    frozen, built = json.loads(meridian_mmm.PRIORS_FILE.read_text()), report["built_priors"]
    assert built["roi_m"]["type"] == "LogNormal"
    assert built["roi_m"]["loc"][job["campaigns"].index("Search_Brand")] == pytest.approx(np.log(46770.15 / 13614.37))
    assert built["roi_m"]["loc"][0] == frozen["roi"]["mu"] and built["roi_m"]["scale"][0] == frozen["roi"]["sigma"]
    assert (built["alpha_m"]["concentration1"], built["alpha_m"]["concentration0"]) == (1.0, 3.0)
    assert built["gamma_c"]["scale"] == frozen["controls_and_noise"]["controls_sigma"]
    assert built["sigma"]["scale"] == frozen["controls_and_noise"]["noise_sigma"]
    assert (built["contribution_n"]["low"], built["contribution_n"]["scale"]) == (0.0, frozen["promotion"]["scale"])
    assert built["slope_m"]["loc"] == 1.0 and built["max_lag"] == 3 and built["knots"] == 1
    d, run = report["diagnostics"], frozen["runs"]["quick"]
    assert (d["chains_used"], d["draws_kept"]) == (run["n_chains"], run["n_keep"])
    spend = pd.read_csv(folder / "input.csv")[[f"spend__{c}" for c in job["campaigns"]]]
    assert meridian_mmm.check_rebuild(meridian_mmm.load_draws(folder), spend) < 1e-6


def _fake_draws(spend, n=40, seed=1):
    """Posterior-like draws for the demo's campaigns (no Meridian needed): curve settings, scalings, and the
    arrays meridian_fit.py exports, built with our own rebuild so the tables can be checked exactly."""
    rng = np.random.default_rng(seed)
    k = spend.shape[1]
    d = {"media_scale": np.asarray(spend[spend > 0].median(), dtype=float), "max_lag": np.int64(3),
         "kpi_stdev": np.float64(50_000.0), "population": np.array([1.0])}
    for prefix in ("", "prior_"):
        d[prefix + "alpha_m"] = rng.uniform(0.1, 0.5, (n, k))
        d[prefix + "ec_m"] = rng.uniform(0.5, 1.5, (n, k))
        d[prefix + "slope_m"] = np.ones((n, k))
        d[prefix + "beta_gm"] = rng.uniform(0.05, 0.3, (n, 1, k))
    d["media_effect"] = meridian_mmm.media_effect(d, spend)
    d["promotion_effect"] = rng.uniform(0, 5_000, (n, len(spend)))
    d["expected"] = 100_000 + d["media_effect"].sum(axis=2) + d["promotion_effect"]
    d["prior_roi"] = rng.lognormal(0.2, 0.9, (n, k))
    return d


def test_results_tables_follow_the_contracts_and_add_up(demo_copy):
    from src.core.tables import load_table
    _, job, inputs = meridian_mmm.write_job(demo_copy, "revenue", mode="prior")
    spend = inputs["spend"][job["campaigns"]]
    draws = _fake_draws(spend)
    meridian_mmm.save_results(job, inputs, {"diagnostics": {"chains_used": 2, "draws_kept": 20}, "wall_seconds": 60,
                                            "meridian_version": "2.3.0", "peak_memory_mb": 1200},
                              draws, {"rhat_max": 1.0, "divergences": 0})       # save_table refuses a missing column
    results = load_table(demo_copy, "model_results").query("model == 'meridian_mmm'").set_index("campaign")
    train = np.arange(len(spend)) < len(spend) - inputs["holdout_periods"]
    expected_roi = np.median(draws["media_effect"][:, train, :].sum(1) / spend[train].sum().to_numpy(), axis=0)
    assert np.allclose(results.loc[job["campaigns"], "roi"], expected_roi)
    assert (results["roi_low"] <= results["roi"]).all() and (results["roi"] <= results["roi_high"]).all()
    assert (results["range_type"] == "90% credible interval").all() and results["prior_roi"].notna().all()
    assert results["mroi"].notna().all() and results["posterior_to_prior_width"].gt(0).all()
    # The revenue split adds up to the prediction every week, and the prediction is Meridian's own.
    split = load_table(demo_copy, "model_decomposition").query("model == 'meridian_mmm'")
    pred = load_table(demo_copy, "model_predictions").query("model == 'meridian_mmm'")
    assert np.allclose(split.groupby("date")["contribution"].sum().to_numpy(), pred["predicted"].to_numpy())
    assert np.allclose(pred["predicted"], draws["expected"].mean(0)) and pred["is_holdout"].sum() == 13
    assert set(split["component"]) == set(job["campaigns"]) | {"promotions", "baseline"}
    fit = load_table(demo_copy, "model_fit").query("model == 'meridian_mmm'").iloc[0]
    assert fit["grain"] == "weekly" and fit["calibrated_on"] == "LT-001" and fit["data_version"] == inputs["data_version"]
    # Response curves are per DAY like every model: at 0 spend, 0 effect.
    curves = load_table(demo_copy, "response_curves").query("model == 'meridian_mmm'")
    assert (curves.groupby("campaign")["contribution"].min() == 0).all()


def test_convergence_gate_follows_the_frozen_rules_without_bfmi():
    from src.measurement.common import check_convergence
    good = {"rhat_max": 1.004, "ess_bulk_min": 900, "ess_tail_min": 700, "divergences": 0, "max_treedepth_share": 0.0,
            "derived_rhat_max": 1.002, "derived_ess_min": 1100}
    assert check_convergence(good) == []                                    # no BFMI key: approved exception
    assert check_convergence({**good, "divergences": 2}) == ["2 divergences (the sampler hit regions it couldn't explore)"]
    assert len(check_convergence({**good, "derived_ess_min": 300, "rhat_max": 1.02})) == 2
    assert check_convergence({**good, "bfmi_min": 0.2})                     # Model 3 still checks BFMI


def test_retry_ladder_is_the_approved_one(demo_copy, monkeypatch):
    """0.9 -> 0.95 -> the long adaptation at 0.95 -> refuse; and nothing is saved when a rule fails."""
    asked = []

    def fake_run(folder):
        job = json.loads((folder / "job.json").read_text())
        asked.append((job["mode"], job["target_accept"]))
        return {"diagnostics": {"chains_used": 2, "draws_kept": 20, "rhat_max": 1.0, "ess_bulk_min": 900,
                                "ess_tail_min": 900, "divergences": 3, "max_steps_share": 0.0}, "wall_seconds": 1}

    monkeypatch.setattr(meridian_mmm, "run_job", fake_run)
    monkeypatch.setattr(meridian_mmm, "load_draws", lambda folder: None)
    monkeypatch.setattr(meridian_mmm, "check_rebuild", lambda draws, spend: 0.0)
    monkeypatch.setattr(meridian_mmm, "convergence", lambda report, *a: {**report["diagnostics"], "max_treedepth_share": 0.0})
    saved = []
    monkeypatch.setattr(meridian_mmm, "save_results", lambda *a: saved.append(a))
    fails = meridian_mmm.fit_and_save(demo_copy, "revenue", say=lambda *_: None)
    assert asked == [("long", 0.9), ("long", 0.95)]              # a real client starts with the long run
    assert fails and "divergences" in fails[0] and saved == []
    from src.core.paths import client_paths
    (client_paths(demo_copy)["root"] / "settings.json").write_text('{"model3_run": "standard"}')   # as the demo
    asked.clear()
    meridian_mmm.fit_and_save(demo_copy, "revenue", say=lambda *_: None)
    assert asked == [("full", 0.9), ("full", 0.95), ("long", 0.95)] and saved == []


def test_meridian_twin_is_a_check_run_only_when_the_calibrated_run_is_current(demo_copy):
    from src.core.tables import data_version, save_rows
    from src.measurement import trust
    row = lambda m: pd.DataFrame([{"model": m, "target": "revenue", "data_version": data_version(demo_copy),
                                   "calibrated_on": "", "grain": "weekly", "train_start": "2024-12-02",
                                   "train_end": "2026-11-23", "holdout_mape": 0.02, "r2": 0.99, "holdout_days": 91}])
    save_rows(row("meridian_mmm_uncalibrated"), demo_copy, "model_fit")
    assert "meridian_mmm_uncalibrated" not in trust.check_runs(demo_copy, "revenue")     # no calibrated run: it counts
    save_rows(row("meridian_mmm"), demo_copy, "model_fit")
    assert trust.check_runs(demo_copy, "revenue") == ("meridian_mmm_uncalibrated",)
