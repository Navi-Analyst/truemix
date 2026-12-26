"""Budget planner (roadmap 6): every guardrail holds in every plan (pass mark 2 of
docs/benchmarks/2026-12-16-budget-planner-plan.md)."""

import json
import shutil

import numpy as np
import pandas as pd
import pytest

from src.core import paths
from src.core.errors import UserError
from src.planning import optimizer

DEMO_RESULTS = paths.PROJECT_ROOT / "clients" / "demo_ecommerce" / "results"


def _with_results(client):
    """Give the test copy the demo's saved model results (the planner never runs a model)."""
    results = paths.client_paths(client)["results"]
    for name in ("response_curves", "model_fit", "channel_advice"):
        shutil.copy(DEMO_RESULTS / f"{name}.csv", results / f"{name}.csv")
    return client


def _settings(client, guardrails):
    (paths.client_paths(client)["root"] / "settings.json").write_text(json.dumps({"guardrails": guardrails}))


def test_every_plan_keeps_the_total_and_every_limit(demo_copy):
    client = _with_results(demo_copy)
    table = optimizer.run(client, say=lambda *_: None)
    seen = optimizer.spend_today_and_seen(client)["seen"]
    assert set(table["model"]) == {"regression", "ridge", "pymc_mmm", "consensus"}
    for name, g in table.groupby("model"):
        g = g.set_index("campaign")
        total = g["current_spend"].sum()
        assert abs(g["recommended_spend"].sum() - total) < 1, name                 # same total budget
        change = g["recommended_spend"] / g["current_spend"] - 1
        assert change.abs().max() <= 0.30 + 1e-3, name                             # +/-30% per campaign
        assert (g["recommended_spend"] <= np.maximum(seen[g.index], g["current_spend"]) + 1).all(), name
        assert (g["recommended_spend"] <= 0.60 * total + 1).all(), name           # max 60% share


def test_dont_move_yet_channels_stay_put(demo_copy):
    client = _with_results(demo_copy)
    advice_path = paths.client_paths(client)["results"] / "channel_advice.csv"
    advice = pd.read_csv(advice_path)
    advice.loc[advice["campaign"] == "YouTube_Awareness", "verdict"] = "wait"
    advice.to_csv(advice_path, index=False)
    table = optimizer.run(client, say=lambda *_: None)
    yt = table[table["campaign"] == "YouTube_Awareness"]
    assert (yt["recommended_spend"] == yt["current_spend"]).all()
    assert (yt["guardrail_applied"].str.contains("don't move money yet")).all()


def test_client_settings_override_the_limits(demo_copy):
    client = _with_results(demo_copy)
    _settings(client, {"max_change": 0.1, "floors": {"Search_Brand": 640}})
    table = optimizer.run(client, say=lambda *_: None)
    change = table["recommended_spend"] / table["current_spend"] - 1
    assert change.abs().max() <= 0.10 + 1e-3
    assert (table.loc[table["campaign"] == "Search_Brand", "recommended_spend"] >= 640 - 1e-6).all()
    _settings(client, {"max_chnage": 0.1})
    with pytest.raises(UserError, match="unknown setting"):
        optimizer.run(client, say=lambda *_: None)


def test_consensus_moves_nothing_when_models_point_opposite_ways():
    up_a = [lambda s: 2 * s, lambda s: 1 * s]          # model A: campaign 1 is better
    up_b = [lambda s: 1 * s, lambda s: 2 * s]          # model B: campaign 2 is better
    lo, hi = np.array([70.0, 70.0]), np.array([130.0, 130.0])
    plans = optimizer.plan({"a": up_a, "b": up_b}, [100, 100], lo, hi)
    assert plans["a"][0] == pytest.approx(130) and plans["b"][1] == pytest.approx(130)
    assert plans["consensus"] == pytest.approx([100, 100])


def test_extra_budget_only_adds_and_uses_exactly_the_new_total(demo_copy):
    client = _with_results(demo_copy)
    _settings(client, {"campaigns": {"YouTube_Awareness": {"lock": True},
                                     "Search_NonBrand": {"max_increase": 0.02}}})
    ctx = optimizer.setup(client)
    plans, (lo, hi, _, _), even = optimizer.make_plans(ctx, extra=0.05)
    today = ctx["today"]
    names = list(ctx["spend"].index)
    for split in list(plans.values()) + [even]:
        assert split.sum() == pytest.approx(today.sum() * 1.05, abs=1)          # all of the extra, no more
        assert (split >= today - 1e-6).all()                                    # nobody is cut
        assert split[names.index("YouTube_Awareness")] == pytest.approx(today[names.index("YouTube_Awareness")])
        assert split[names.index("Search_NonBrand")] <= today[names.index("Search_NonBrand")] * 1.02 + 1e-6
    impact = optimizer.impact(ctx, even)
    assert set(impact) == set(ctx["models"]) and all(v > 0 for v in impact.values())


def test_budget_cut_only_cuts_takes_exactly_the_cut_and_keeps_locks(demo_copy):
    """Plan 2026-12-23: a cut takes out exactly the share asked, from no one more than their largest cut
    (the larger of 10% and twice the cut, or the user's own), and leaves locked campaigns alone."""
    client = _with_results(demo_copy)
    _settings(client, {"campaigns": {"YouTube_Awareness": {"lock": True},
                                     "Search_NonBrand": {"max_decrease": 0.03}}})
    ctx = optimizer.setup(client)
    today, names = ctx["today"], list(ctx["spend"].index)
    for cut in (0.05, 0.10):
        plans, (lo, hi, _, _), even = optimizer.make_plans(ctx, extra=-cut)
        for split in list(plans.values()) + [even]:
            assert split.sum() == pytest.approx(today.sum() * (1 - cut), abs=1)
            assert (split <= today + 1e-6).all()                                    # nobody gets more
            assert (split >= today * (1 - max(0.10, 2 * cut)) - 1e-6).all()
            assert split[names.index("YouTube_Awareness")] == pytest.approx(today[names.index("YouTube_Awareness")])
            assert split[names.index("Search_NonBrand")] >= today[names.index("Search_NonBrand")] * 0.97 - 1e-6
        assert all(v < 0 for v in optimizer.impact(ctx, even).values())          # less spend, less revenue
    assert optimizer.scenario_name(-0.05) == "-5% budget"
    tight = optimizer.setup(client, campaigns={c: {"max_decrease": 0.01} for c in names})
    with pytest.raises(UserError, match="cut of only"):
        optimizer.make_plans(tight, extra=-0.05)


def test_own_limits_per_campaign_and_plain_errors(demo_copy):
    client = _with_results(demo_copy)
    _settings(client, {"campaigns": {"Search_Brand": {"max_decrease": 0.0, "max_increase": 0.0}}})
    table = optimizer.run(client, say=lambda *_: None)
    brand = table[table["campaign"] == "Search_Brand"]
    assert (brand["recommended_spend"] == brand["current_spend"]).all()
    _settings(client, {"campaigns": {"Direct_Mail": {"lock": True}}})
    with pytest.raises(UserError, match="no spend in the data"):
        optimizer.run(client, say=lambda *_: None)
    _settings(client, {"max_change": 0.01})
    with pytest.raises(UserError, match="room for only"):
        optimizer.run(client, say=lambda *_: None, extra=0.05)


# ---------------------------------------------------------------- test planner (2026-12-20)
from src.core.tables import load_table


def _demo_results(client):
    """Every saved demo result table (the test planner reads several)."""
    for f in DEMO_RESULTS.glob("*.csv"):
        shutil.copy(f, paths.client_paths(client)["results"] / f.name)


def test_test_plan_gives_every_spending_channel_one_runnable_test(demo_copy):
    """Holdouts where the models are unsure what a channel earns; budget changes never overlap (two channels
    changing at once can't be told apart); no test runs in a holiday period; tests start after the data and today."""
    from src.core.profiles import is_holiday, load_profile
    from src.planning import test_planner
    _demo_results(demo_copy)
    plan = test_planner.plan(demo_copy, "revenue")
    ads = load_table(demo_copy, "ads_daily")
    spending = ads[ads["date"] > ads["date"].max() - pd.Timedelta(days=90)].groupby("campaign")["spend"].sum()
    assert set(plan["campaign"]) == set(spending[spending > 0].index)
    assert list(plan["rank"]) == list(range(1, len(plan) + 1))
    # The channel the trust check ranks first for a lift test is planned as a holdout, first.
    top = load_table(demo_copy, "trust_actions").query("kind == 'lift_test'")["channel"].iloc[0]
    assert plan.iloc[0]["campaign"] == top and plan.iloc[0]["test"] == "holdout"
    profile = load_profile(demo_copy)
    tests = plan[plan["test"] != "none"]
    for _, r in tests.iterrows():
        days = pd.date_range(r["start_date"], r["end_date"])
        assert r["start_date"].day_of_week == 0 and len(days) == 7 * r["weeks"]          # whole Monday-Sunday weeks
        assert days[0] > ads["date"].max() and days[0] >= pd.Timestamp.today().normalize()
        assert not any(is_holiday(d, profile) for d in days)
        assert r["sales_change_low"] <= r["sales_change_high"]
    budget = tests[tests["test"] != "holdout"].sort_values("start_date")
    assert (budget["start_date"].iloc[1:].to_numpy() > budget["end_date"].iloc[:-1].to_numpy()).all()
    assert (tests.loc[tests["test"] == "holdout", "spend_change"] < 0).all()             # a holdout saves spend
    assert set(load_table(demo_copy, "test_plan")["campaign"]) == set(plan["campaign"])   # saved


def test_test_plan_waits_for_model_results(demo_copy):
    from src.planning import test_planner
    assert test_planner.plan(demo_copy, "revenue").empty
