"""Measurement: both models run end to end on the clean demo tables and give sensible output."""

import numpy as np
import pandas as pd
import pytest

from src.core.errors import UserError
from src.core.tables import load_table
from src.measurement import regression, ridge


@pytest.mark.parametrize("model", [regression, ridge], ids=["regression", "ridge"])
def test_model_runs_end_to_end(demo_copy, model):
    inputs, results, fit_row = model.fit(demo_copy, "revenue")
    assert len(results) == inputs["spend"].shape[1]                 # one row per campaign
    assert (results["roi"] > 0).all()
    assert (results["roi_low"] <= results["roi"]).all() and (results["roi"] <= results["roi_high"]).all()
    assert fit_row["holdout_mape"].item() < 0.05
    assert "promotion_discount" in inputs["controls"].columns       # promotions reach the models
    saved = load_table(demo_copy, "model_results")
    assert set(saved["target"]) == {"revenue"}


def test_compare_leaves_out_results_from_older_data(demo_copy):
    from src.core.tables import save_table
    from src.measurement.compare import compare

    regression.fit(demo_copy, "revenue")
    *_, stale = compare(demo_copy, "revenue")
    assert stale == []                                   # fresh results are compared

    site = load_table(demo_copy, "site_daily")           # the client re-publishes changed data
    site.loc[0, "revenue"] += 1
    save_table(site, demo_copy, "site_daily")
    with pytest.raises(UserError, match="ran on older data"):
        compare(demo_copy, "revenue")


def test_both_kinds_of_roi_are_saved(demo_copy):
    _, results, _ = ridge.fit(demo_copy, "revenue")
    assert results[["mroi", "mroi_low", "mroi_high"]].notna().all().all()
    assert ((results["mroi_low"] <= results["mroi"]) & (results["mroi"] <= results["mroi_high"])).all()


def test_comparison_labels():
    """Hand-made estimates and ranges, no model run needed."""
    import pandas as pd
    from src.measurement.compare import _labels

    s = lambda *v: pd.Series(v, dtype=float)
    assert _labels(s(1.5), s(1.3), s(1.7), True) == ("only one model", "ok", "yes")
    assert _labels(s(1.5, 1.6), s(1.2, 1.3), s(1.8, 1.9), True) == ("agree", "ok", "yes")
    assert _labels(s(0.5, 0.6), s(0.4, 0.5), s(0.7, 0.8), True) == ("agree", "ok", "no")
    assert _labels(s(0.5, 0.6), s(0.05, 0.1), s(1.9, 2.0), True) == ("agree", "weak", "uncertain")
    assert _labels(s(1.0, 3.0), s(0.9, 2.8), s(1.1, 3.2), True)[0] == "disagree"
    assert _labels(s(1.0, 2.0), s(0.8, 1.5), s(1.6, 2.5), True)[0] == "partly"
    assert _labels(s(1.5, 1.6), s(1.2, 1.3), s(1.8, 1.9), False)[2] == ""          # counts: no pays_back


def test_experiment_check_compares_lift_tests_with_models(demo_copy):
    from src.measurement.compare import compare, experiment_check

    regression.fit(demo_copy, "revenue")
    _, _, results, *_ = compare(demo_copy, "revenue")
    check = experiment_check(demo_copy, results, "revenue")
    assert list(check["test"]) == ["LT-001", "LT-002"]
    assert check.loc[check["campaign"] == "Search_Brand", "regression_says"].item().startswith("too low")


def _set_window(client, start, end):
    import json
    from src.core.paths import client_paths
    (client_paths(client)["root"] / "settings.json").write_text(json.dumps({"start_date": start, "end_date": end}))


def test_modelling_window_limits_the_data(demo_copy):
    from src.core.tables import data_version
    from src.measurement.prepare import build_inputs

    full = build_inputs(demo_copy)
    before = data_version(demo_copy)
    _set_window(demo_copy, "2025-06-01", "2026-09-30")
    inputs = build_inputs(demo_copy)
    assert inputs["dates"][0] == pd.Timestamp("2025-06-01") and inputs["dates"][-1] == pd.Timestamp("2026-09-30")
    assert len(inputs["dates"]) < len(full["dates"]) and inputs["warnings"] == []
    assert data_version(demo_copy) != before          # a new window makes old results stale


def test_short_window_warns_and_too_short_stops(demo_copy):
    from src.measurement.prepare import build_inputs

    _set_window(demo_copy, "2026-01-01", "2026-11-24")
    assert "only" in build_inputs(demo_copy)["warnings"][0]
    _set_window(demo_copy, "2026-06-01", "2026-11-24")
    with pytest.raises(UserError, match="needs at least"):
        build_inputs(demo_copy)


def test_blank_revenue_day_stops_the_models_instead_of_becoming_zero(demo_copy):
    from src.core.tables import save_table
    from src.measurement.prepare import build_inputs

    site = load_table(demo_copy, "site_daily")
    site.loc[[5, 6], "revenue"] = float("nan")
    save_table(site, demo_copy, "site_daily")
    with pytest.raises(UserError, match=r"Sales days missing: .*\(2 days\)"):
        build_inputs(demo_copy, "revenue")


def test_all_models_report_90_percent_ranges(demo_copy):
    for model in (regression, ridge):
        _, results, _ = model.fit(demo_copy, "revenue")
        assert results["range_type"].str.startswith("90%").all()


def test_user_errors_print_plainly_on_the_command_line():
    """A problem the user can fix prints one clear message, not a wall of Python error text."""
    import subprocess
    import sys
    run = subprocess.run([sys.executable, "-m", "src.measurement.compare", "no_such_client"],
                         capture_output=True, text=True, timeout=120)
    assert run.returncode != 0
    assert "No client called 'no_such_client'" in run.stderr
    assert "Traceback" not in run.stderr


def test_test_used_for_calibration_is_not_shown_as_independent(demo_copy):
    from src.measurement.compare import compare, experiment_check

    regression.fit(demo_copy, "revenue")
    _, _, results, fit, *_ = compare(demo_copy, "revenue")
    fit = fit.assign(calibrated_on="LT-001")                 # pretend the model learned from LT-001
    check = experiment_check(demo_copy, results, "revenue", fit).set_index("test")
    assert check.at["LT-001", "regression_says"] == "used to calibrate (not independent)"
    assert check.at["LT-002", "regression_says"] != "used to calibrate (not independent)"
    assert set(check["compared_with"]) == {"what the model says the test would lose"}   # both demo tests are holdouts


def test_daily_split_adds_up_to_the_prediction():
    import numpy as np
    from src.measurement.common import decomposition_parts
    rng = np.random.default_rng(0)
    inputs = {"spend": pd.DataFrame(columns=["A", "B"]), "controls": pd.DataFrame(columns=["trend", "promotion_discount"])}
    X = np.column_stack([np.ones(50), rng.random((50, 4))])
    coefs = rng.normal(size=5)
    parts = decomposition_parts(inputs, X, coefs, first_media=3, media_coefs=np.clip(coefs[3:], 0, None))
    assert set(parts) == {"A", "B", "promotions", "baseline"}
    assert np.allclose(sum(parts.values()), X @ coefs)


def test_saved_split_covers_every_component(demo_copy):
    inputs, results, _ = regression.fit(demo_copy, "revenue")
    d = load_table(demo_copy, "model_decomposition")
    assert set(d["component"]) == set(inputs["spend"].columns) | {"baseline", "promotions"}
    total, actual = d["contribution"].sum(), inputs["y"].sum()
    assert abs(total / actual - 1) < 0.02                         # the parts add up to (about) all revenue


def test_lift_tests_are_checked_over_the_same_weeks(demo_copy):
    from src.measurement.compare import compare, experiment_check
    regression.fit(demo_copy, "revenue")
    _, _, results, fit, *_ = compare(demo_copy, "revenue")
    check = experiment_check(demo_copy, results, "revenue", fit)
    assert set(check["compared_with"]) == {"what the model says the test would lose"}


def test_holdout_is_judged_on_what_the_model_says_going_dark_loses(demo_copy):
    """Stats review 2026-12-20 #2: a holdout measures the result LOST while the ads are off in the test
    weeks, not the model's credit in those weeks (carry-over from earlier spend keeps working)."""
    from src.core.tables import load_table
    from src.measurement.common import lift_test_predictions
    from src.measurement.prepare import adstock, build_inputs
    inputs = build_inputs(demo_copy, "revenue")

    # No carry-over, straight line: going dark loses exactly the coefficient per $ not spent.
    table = lift_test_predictions(demo_copy, "toy", inputs, lambda c, x: 2.0 * x)
    assert set(table["test_id"]) == {"LT-001", "LT-002"} and np.allclose(table["roi"], 2.0)

    # With carry-over: the loss in the test weeks is below the credit in those weeks (earlier spend keeps working).
    effect = lambda c, x: np.vstack([2.0 * adstock(x, 0.6), 2.2 * adstock(x, 0.6)])     # 2 "draws"
    table = lift_test_predictions(demo_copy, "toy", inputs, effect).set_index("test_id")
    test = load_table(demo_copy, "lift_tests").set_index("test_id").loc["LT-001"]
    days = (inputs["dates"] >= pd.Timestamp(test["start_date"])) & (inputs["dates"] <= pd.Timestamp(test["end_date"]))
    spend = inputs["spend"][test["campaign"]].to_numpy()
    credit = 2.1 * adstock(spend, 0.6)[days].sum() / spend[days].sum()
    assert table.loc["LT-001", "roi"] < credit
    assert table.loc["LT-001", "roi_low"] <= table.loc["LT-001", "roi"] <= table.loc["LT-001", "roi_high"]
    assert set(load_table(demo_copy, "model_lift_tests")["model"]) >= {"toy"}


def test_replayed_next_dollar_roi_matches_the_curve_based_one(demo_copy):
    """The general 'replay history with +10% spend' method agrees with the steady-state curve
    method where both apply (here: a campaign with the demo's true curve)."""
    import numpy as np
    from src.measurement.common import current_spend, marginal_roi, marginal_roi_by_simulation
    from src.measurement.prepare import adstock, build_inputs

    spend = build_inputs(demo_copy, "revenue")["spend"]
    c, decay, shape, half_x = "Search_NonBrand", 0.2, 1.2, 1.3
    half = half_x * adstock(spend[c].to_numpy(), decay).mean()
    hill = lambda x: x ** shape / (x ** shape + half ** shape)

    def predict(table):                                          # 2 "draws" with different scales
        effect = hill(adstock(table[c].to_numpy(), decay))
        return np.vstack([1000 * effect, 1100 * effect])

    replayed = marginal_roi_by_simulation(predict, spend, c)
    curve = marginal_roi(lambda s: np.array([1000, 1100]) * hill(s / (1 - decay)), current_spend({"spend": spend})[c])
    assert replayed.shape == (2,)
    assert np.allclose(replayed, curve, rtol=0.08)


def test_weekly_inputs_drop_part_weeks(demo_copy):
    from src.measurement.prepare import build_inputs, to_weekly
    daily = build_inputs(demo_copy, "revenue")
    weekly = to_weekly(daily)
    assert len(weekly["dates"]) == 104 and weekly["part_weeks_dropped"] == 1      # the 2-day tail is dropped
    assert (weekly["dates"].day_of_week == 0).all()                                # dated by Monday
    assert "weekend" not in weekly["controls"] and weekly["controls"]["black_friday_week"].between(0, 1).all()
    assert weekly["y"].sum() == pytest.approx(daily["y"].iloc[:-2].sum())          # nothing else lost


def test_each_lift_test_is_one_calibration_row(demo_copy):
    from src.measurement.common import lift_test_rows
    tests = load_table(demo_copy, "lift_tests")
    rows = lift_test_rows(tests, "revenue", ["LT-001"])
    assert len(rows) == 1                                                        # one row, not one per week
    r = rows.iloc[0]
    assert (round(r.x, 1), round(r.delta_x, 1), round(r.delta_y, 1), round(r.sigma, 1)) == (3403.6, -3403.6, -11692.5, 1363.2)
    assert lift_test_rows(tests, "transactions", ["LT-001"]).empty               # tests were measured on revenue


def test_model_3_builds_with_frozen_priors_and_one_calibration_row(demo_copy):
    """Model 3 is built (not sampled) from the frozen priors, with LT-001 as one calibration row."""
    import numpy as np
    from src.measurement import pymc_mmm

    model = pymc_mmm.build(demo_copy, "revenue")
    assert model["calibrated_on"] == "LT-001"
    assert len(model["y"]) == 104 and (~model["train"]).sum() == 13
    groups = dict(zip(model["campaigns"], model["groups"]))
    assert groups["Search_Brand"] == "concave" and groups["YouTube_Awareness"] == "s_allowed"
    calibration = [v for v in model["mmm"].model.observed_RVs if "lift" in v.name]
    assert len(calibration) == 1 and int(np.prod(calibration[0].type.shape)) == 1     # one row, not one per week
    assert pymc_mmm.build(demo_copy, "revenue", calibrated=False)["calibrated_on"] == ""


def test_model_3_sampler_gets_the_settings_we_ask_for(demo_copy, monkeypatch):
    """Guards the bug found on 2026-12-12: settings passed the wrong way were silently ignored,
    so every run used the library's defaults. A tiny run must use exactly what we ask for."""
    from src.measurement import pymc_mmm
    monkeypatch.setitem(pymc_mmm.RUNS, "quick", dict(chains=1, draws=30, tune=30, target_accept=0.99))
    model = pymc_mmm.build(demo_copy, "revenue")
    pymc_mmm.fit(model, "quick")
    stats = model["mmm"].idata.sample_stats
    assert stats.sizes["chain"] == 1 and stats.sizes["draw"] == 30
    assert float(stats["mean_tree_accept"].mean()) > 0.95                 # the careful setting really applied


def test_answer_key_shows_what_the_priors_alone_would_say(demo_copy):
    """A model that saves its prior-only ROIs gets a '(prior only)' reference row and range widths."""
    from src.measurement.compare import truth_scores
    _, results, _ = regression.fit(demo_copy, "revenue")
    fake = results.assign(model="pymc_mmm", prior_roi=1.2, prior_roi_low=0.3, prior_roi_high=5.0,
                          prior_mroi=1.0, prior_mroi_low=0.2, prior_mroi_high=4.0)
    scores = truth_scores(demo_copy, fake)
    assert "pymc_mmm (prior only)" in scores.index
    assert {"avg_range_width", "next_$_range_width"} <= set(scores.columns)


def test_weekly_setting_gives_every_model_the_same_weeks(demo_copy):
    """"grain": "weekly" in settings.json makes Models 1-2 work on full Monday-Sunday weeks, still
    reporting spend levels per day; and it marks results from the daily setting as out of date."""
    import json
    from src.core.paths import client_paths
    from src.core.tables import data_version
    from src.measurement import regression
    from src.measurement.prepare import build_inputs, to_weekly

    by_hand, before = to_weekly(build_inputs(demo_copy)), data_version(demo_copy)
    (client_paths(demo_copy)["root"] / "settings.json").write_text(json.dumps({"grain": "weekly"}))
    inputs = build_inputs(demo_copy)
    assert inputs["grain"] == "weekly" and inputs["spend"].equals(by_hand["spend"])
    assert to_weekly(inputs) is inputs                                   # already weekly: not squeezed twice
    assert data_version(demo_copy) != before

    _, results, fit_row = regression.fit(demo_copy)
    assert fit_row["grain"][0] == "weekly"
    recent = inputs["spend"].iloc[-13:].mean() / 7
    assert np.allclose(results.set_index("campaign")["mroi_spend_level"], recent[results["campaign"]], atol=0.01)


def test_carry_over_is_longer_only_when_there_is_tv():
    """Frozen prior: 4 weeks of carry-over, 8 only for TV."""
    import json
    from src.core.profiles import PROFILES_DIR
    from src.measurement.pymc_mmm import _carry_over

    profile = json.loads((PROFILES_DIR / "ecommerce.json").read_text())
    inputs = {"spend": pd.DataFrame({"A": [1.0], "B": [1.0]}), "platform_of": {"A": "google_ads", "B": "meta_ads"}}
    assert _carry_over(profile, inputs) == (4, True)
    assert _carry_over(profile, {**inputs, "platform_of": {"A": "google_ads", "B": "tv"}}) == (8, True)


def test_model_2_refuses_when_too_few_settings_are_usable(demo_copy, monkeypatch):
    """It used to crash with none left, or quietly build a range from a handful (Heusch benchmark)."""
    monkeypatch.setattr(ridge, "CANDIDATES", 5)
    with pytest.raises(UserError, match="can't give a reliable answer"):
        ridge.fit(demo_copy, "revenue")


def test_model_3_copes_with_paused_and_brand_new_campaigns(demo_copy, monkeypatch):
    """Both crashed Model 3 on 23 of 24 real brands (Conjura): a campaign paused for the last 13 weeks,
    and one that only starts in the hidden weeks."""
    from src.core.tables import save_table
    from src.measurement import pymc_mmm

    ads = load_table(demo_copy, "ads_daily")
    last = ads["date"].max()
    ads.loc[(ads["campaign"] == "YouTube_Awareness") & (ads["date"] > last - pd.Timedelta(days=120)), ["spend", "impressions", "clicks"]] = 0   # paused: no delivery either
    ads.loc[(ads["campaign"] == "Awareness_Spark") & (ads["date"] < last - pd.Timedelta(days=30)), ["spend", "impressions", "clicks"]] = 0
    save_table(ads, demo_copy, "ads_daily")

    monkeypatch.setitem(pymc_mmm.RUNS, "quick", dict(chains=2, draws=30, tune=30, target_accept=0.9))
    model, info, _ = pymc_mmm.run_with_rules(demo_copy, "revenue", "quick", calibrated=False)
    assert "Awareness_Spark" not in model["campaigns"]
    assert any("Awareness_Spark" in w for w in model["inputs"]["warnings"])
    assert np.isfinite(info["d"]["derived_rhat_max"])
    results = pymc_mmm.results_tables(model)[0].set_index("campaign")
    assert np.isnan(results.at["YouTube_Awareness", "mroi"]) and results.at["YouTube_Awareness", "roi"] > 0


def test_a_paused_campaign_is_labelled_paused_not_disagree():
    from src.measurement.compare import _labels
    blank = pd.Series([np.nan, np.nan])
    assert _labels(blank, blank, blank, True) == ("paused", "n/a", "n/a")


def test_model_3_uses_the_long_run_for_real_clients_and_standard_for_the_demo(demo_copy):
    """2026-12-15: the long run is the default; the demo stays on the run its frozen targets were set on."""
    import json
    from src.core.paths import client_paths
    from src.core.profiles import model3_run

    from src.core.paths import PROJECT_ROOT
    assert json.loads((PROJECT_ROOT / "clients" / "demo_ecommerce" / "settings.json").read_text())["model3_run"] == "standard"   # the real demo
    settings = client_paths(demo_copy)["root"] / "settings.json"
    settings.write_text(json.dumps({"model3_run": "standard"}))
    assert model3_run(demo_copy) == "standard"
    settings.write_text("{}")
    assert model3_run(demo_copy) == "long"                          # any client without the setting
    settings.write_text(json.dumps({"model3_run": "longer"}))
    with pytest.raises(UserError, match="long or standard"):
        model3_run(demo_copy)


def test_trust_check_flags_steady_spend_and_twin_channels(demo_copy):
    """Data-only trust check (rules: docs/benchmarks/2026-12-15-trust-check-plan.md)."""
    from src.core.tables import save_table
    from src.measurement.trust import channel_lights, check

    table = check(demo_copy, "revenue")
    assert set(table["status"]) <= {"green", "amber", "red"}
    save_table(table, demo_copy, "trust_check")                     # meets the contract

    ads = load_table(demo_copy, "ads_daily")
    ads.loc[ads["campaign"] == "PMax_Shopping", "spend"] = 100.0     # perfectly steady spend
    twin = ads[ads["campaign"] == "Search_NonBrand"].assign(campaign="Search_Twin")
    twin["spend"] = twin["spend"] * 0.5                              # moves exactly with Search_NonBrand
    save_table(pd.concat([ads, twin]), demo_copy, "ads_daily")
    table = check(demo_copy, "revenue").set_index(["campaign", "check"])
    assert table.loc[("PMax_Shopping", "spend_variation"), "status"] == "red"
    assert table.loc[("Search_Twin", "moves_with_another_channel"), "status"] == "red"
    assert "Search_NonBrand" in table.loc[("Search_Twin", "moves_with_another_channel"), "reason"]
    lights = channel_lights(table.reset_index()).set_index("campaign")["light"]
    assert lights["PMax_Shopping"] == "red"


def test_a_data_version_made_only_of_digits_stays_text(demo_copy):
    """Found 2026-12-15: '01238982' was read back as the number 1238982, so good results looked stale."""
    from src.core.tables import save_table
    save_table(pd.DataFrame({"model": ["m"], "target": ["revenue"], "data_version": ["01238982"], "train_start": [""],
                             "train_end": [""], "holdout_mape": [0.1], "r2": [0.9], "calibrated_on": [""]}),
               demo_copy, "model_fit")
    assert load_table(demo_copy, "model_fit")["data_version"][0] == "01238982"


def test_trust_check_after_the_models(demo_copy):
    """Step 2 (rules: docs/benchmarks/2026-12-15-trust-check-step2-plan.md) reads saved results only."""
    from src.core.tables import save_table
    from src.measurement.trust import after_models, check

    regression.fit(demo_copy, "revenue")
    table = after_models(demo_copy, "revenue").set_index("check")
    assert table.loc["models_missing", "status"] == "amber"            # only Model 1 was run
    assert "Model 2" in table.loc["models_missing", "reason"]
    assert set(table["stage"]) == {"after_models"}
    save_table(pd.concat([check(demo_copy, "revenue"), table.reset_index()]), demo_copy, "trust_check")


def test_top_3_asks_for_the_promotions_file_first_when_it_is_missing(demo_copy):
    from src.core.paths import client_paths
    from src.core.tables import save_table
    from src.measurement.trust import check, what_would_help

    (client_paths(demo_copy)["standard"] / "marketing_events.csv").unlink()
    actions = what_would_help(check(demo_copy, "revenue"))
    assert len(actions) <= 3 and actions["rank"].tolist() == list(range(1, len(actions) + 1))
    assert "promotions" in actions["action"].iloc[0]
    save_table(actions, demo_copy, "trust_actions")                  # meets the contract


def test_what_if_adds_an_imagined_test_and_explains_it(demo_copy):
    """Step 4a: the imagined test enters Model 3 like a real one (build only, no sampling) and is never saved."""
    from src.measurement import pymc_mmm
    from src.measurement.trust import what_if_sentence

    test = pd.DataFrame([{"test_id": "WHAT-IF", "campaign": "Search_Brand", "x": 5000.0, "delta_x": -5000.0,
                          "delta_y": -4000.0, "sigma": 600.0}])
    model = pymc_mmm.build(demo_copy, "revenue", calibrated=False, extra_tests=test)
    assert model["calibrated_on"] == "WHAT-IF"
    w = pd.DataFrame([{"channel": "Search_Brand", "measure": m, "before_low": 0.2, "before_high": 3.0,
                       "after_low": lo, "after_high": hi, "reliable": True}
                      for m, lo, hi in [("average ROI", 0.7, 1.1), ("next-dollar ROI", 0.21, 2.95)]])
    text = what_if_sentence(w)
    assert "narrow PyMC-Marketing's range for its return per $1 from" in text and "say little about the next $1" in text


def test_one_off_events_become_controls_and_what_if_weeks_explains_them(demo_copy):
    """Step 4b: each one-off event (e.g. an unexplained week) becomes its own 0/1 control; the sentence says
    whether any channel moves by more than 20%."""
    from src.core.tables import save_table
    from src.measurement.prepare import build_inputs
    from src.measurement.trust import weeks_sentence

    events = load_table(demo_copy, "marketing_events")
    week = pd.DataFrame({"date": pd.date_range("2025-10-06", periods=7), "event_type": "one_off",
                         "name": "week_20251006", "value": 1})
    save_table(pd.concat([events, week]), demo_copy, "marketing_events")
    controls = build_inputs(demo_copy)["controls"]
    assert controls["event_week_20251006"].sum() == 7 and "promotion_discount" in controls

    w = pd.DataFrame([{"channel": "Meta", "model": "regression", "before_mid": 2.0, "after_mid": a, "reliable": True}
                      for a in (1.5, 2.1)])
    assert "Meta $2.00 → $1.50 (regression)" in weeks_sentence(w)
    assert "don't change the answer" in weeks_sentence(w.iloc[[1]])


def test_one_button_refresh_fixes_clear_errors_and_holds_back_unclear_ones(demo_copy):
    """2026-12-15: identical duplicates are fixed automatically (logged, can be undone); an unclear issue
    keeps the last approved data in use and is reported as waiting."""
    from src.core.paths import client_paths
    from src.data_ops.fixes import load_rules, undo_automatic
    from src.refresh import refresh

    quiet = lambda *_: None
    raw = client_paths(demo_copy)["data"] / "meta_ads_export.csv"
    lines = raw.read_text().splitlines()
    raw.write_text("\n".join(lines + [lines[200]]) + "\n")              # the same day exported twice
    refresh(demo_copy, models=("regression",), what_if=False, say=quiet)
    log = load_table(demo_copy, "refresh_log").iloc[-1]
    assert log["auto_fixed"] == 1 and log["waiting_issues"] == 0 and bool(log["data_updated"])
    assert any(r.get("decided_by") == "automatic" for r in load_rules(demo_copy))
    assert len(load_table(demo_copy, "channel_advice")) == 7

    refresh(demo_copy, models=("regression",), what_if=False, say=quiet)   # nothing changed: model not re-run
    assert load_table(demo_copy, "refresh_log").iloc[-1]["models_unchanged"] == "regression"

    assert undo_automatic(demo_copy) == 1                             # undo: the duplicate waits for a person
    clean_before = load_table(demo_copy, "ads_daily")
    refresh(demo_copy, models=("regression",), what_if=False, say=quiet)
    log = load_table(demo_copy, "refresh_log").iloc[-1]
    assert log["auto_fixed"] == 0 and log["waiting_issues"] == 1      # ... and is NOT fixed automatically again
    assert not bool(log["data_updated"])
    assert len(load_table(demo_copy, "ads_daily")) == len(clean_before)

    lines[150] = lines[150].replace(lines[150].split(",")[2], "-" + lines[150].split(",")[2], 1)   # unclear: negative spend
    raw.write_text("\n".join(lines) + "\n")
    refresh(demo_copy, models=("regression",), what_if=False, say=quiet)
    log = load_table(demo_copy, "refresh_log").iloc[-1]
    assert log["waiting_issues"] >= 1 and not bool(log["data_updated"])
    assert len(load_table(demo_copy, "ads_daily")) == len(clean_before)  # the last approved data stays in use


def test_change_log_lines_up_and_old_lift_test_rows_are_repaired(demo_copy):
    """Found 2026-12-15: lift-test decisions carried an extra 'ref' field the log's header didn't have."""
    from src.core.paths import client_paths
    from src.data_ops.fixes import LOG_COLUMNS, read_log
    log = client_paths(demo_copy)["log"]
    log.write_text("id,check,decision,decided_at\nA,Duplicate rows,approved,2026-11-27\n"
                   "B,Lift tests,LT-002,approved,2026-11-29\n")
    table = read_log(demo_copy)
    assert list(table.columns) == LOG_COLUMNS
    assert table.loc[1, "ref"] == "LT-002" and table.loc[1, "decision"] == "approved"


def test_a_channel_that_stopped_spending_gets_no_next_dollar_answer(demo_copy):
    """Found on a real brand (2026-12-21): its Shopping campaign had stopped 16 months before the data ended,
    yet Model 1's straight line still gave a next-dollar return, and the advice said "Room to grow".
    A channel with no recent spend has no next dollar to judge: every model leaves it blank -> "Paused"."""
    from src.core.tables import save_table
    from src.measurement.compare import compare
    ads = load_table(demo_copy, "ads_daily")
    stop = pd.to_datetime(ads["date"]).max() - pd.Timedelta(days=150)
    ads.loc[(ads["campaign"] == "Awareness_Spark") & (pd.to_datetime(ads["date"]) > stop), ["spend", "impressions", "clicks"]] = 0
    save_table(ads, demo_copy, "ads_daily")
    _, results, _ = regression.fit(demo_copy, "revenue")
    stopped = results[results["campaign"] == "Awareness_Spark"].iloc[0]
    assert np.isnan(stopped["mroi"]) and np.isnan(stopped["mroi_low"]) and np.isnan(stopped["mroi_high"])
    assert results[results["campaign"] != "Awareness_Spark"]["mroi"].notna().all()
    table = compare(demo_copy, "revenue")[4]
    assert table.set_index("campaign").loc["Awareness_Spark", "agreement"] == "paused"
