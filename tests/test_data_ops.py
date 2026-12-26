"""Data Ops: the checks find exactly the planted problems, and approved fixes clear them."""

import pandas as pd
import pytest

from src.data_ops.checks import run_checks
from src.data_ops.fixes import apply_all_fixes, issue_id, load_rules
from src.data_ops.load_data import load_client


def _issues(client, fixed=False):
    tables, report = load_client(client)
    if fixed:
        tables = apply_all_fixes(tables, load_rules(client))
    return run_checks(tables, report)[1]


def test_raw_demo_data_has_exactly_the_planted_issues(demo_copy):
    counts = _issues(demo_copy)["check"].value_counts().to_dict()
    assert counts == {"Duplicate rows": 3, "Missing dates": 1, "Negative values": 1,
                      "Clicks > impressions": 1, "Spend spikes": 2,
                      "Lift tests": 1}                       # LT-002's type was left blank on purpose


def test_real_black_friday_push_is_flagged(demo_copy):
    spikes = _issues(demo_copy).query("check == 'Spend spikes'")
    assert ("Retargeting_DPA", "2025-11-28") in {(r.campaign, f"{pd.Timestamp(r.date):%Y-%m-%d}")
                                                 for r in spikes.itertuples()}


def test_saved_decisions_leave_only_the_kept_issue(demo_copy):
    remaining = _issues(demo_copy, fixed=True)
    kept = {r["id"] for r in load_rules(demo_copy) if r["decision"] == "rejected"}
    assert len(remaining) == 1
    assert issue_id(remaining.iloc[0]) in kept


def test_promotions_file_is_loaded(demo_copy):
    tables, report = load_client(demo_copy)
    events = tables["marketing_events"]
    assert len(events) > 0 and set(events["event_type"]) == {"promotion"}
    assert (report.loc[report["platform"] == "promotions", "status"] == "loaded").all()


def test_renamed_column_is_reported_not_a_crash(demo_copy):
    from src.core.paths import client_paths
    path = client_paths(demo_copy)["data"] / "google_ads_export.csv"
    pd.read_csv(path).rename(columns={"Cost": "Cost (USD)"}).to_csv(path, index=False)
    issues = _issues(demo_copy)
    assert issues["detail"].str.contains("expected column\\(s\\) missing: Cost").any()


def test_unreadable_numbers_are_reported(demo_copy):
    """Numbers written as text (e.g. "1,234.50") are counted and reported, not silently blanked."""
    from src.core.paths import client_paths
    path = client_paths(demo_copy)["data"] / "tiktok_ads_export.csv"
    raw = pd.read_csv(path, dtype=str)
    raw.loc[:1, "Cost"] = "1,234.50"
    raw.to_csv(path, index=False)
    issues = _issues(demo_copy)
    assert issues["detail"].str.contains("2 value(s) could not be read as numbers", regex=False).any()


def test_lift_tests_are_loaded(demo_copy):
    tables, report = load_client(demo_copy)
    tests = tables["lift_tests"]
    assert list(tests["test_id"]) == ["LT-001", "LT-002"]
    assert set(tests["platform"]) == {"google_ads", "meta_ads"}         # platform comes from each row
    assert pd.api.types.is_datetime64_any_dtype(tests["start_date"])
    assert (report.loc[report["kind"] == "lift_tests", "status"] == "loaded").all()


def test_bad_lift_test_is_flagged(demo_copy):
    from src.core.paths import client_paths
    path = client_paths(demo_copy)["data"] / "lift_tests_export.csv"
    raw = pd.read_csv(path)
    raw.loc[0, "Campaign"] = "No_Such_Campaign"
    raw.loc[1, "Std. error"] = 0
    raw.to_csv(path, index=False)
    details = _issues(demo_copy).query("check == 'Lift tests'")["detail"]
    assert details.str.contains("not in the ads data").any()
    assert details.str.contains("standard error must be above 0").any()


def test_blank_numbers_are_reported(demo_copy):
    """An empty revenue cell must be flagged, not silently counted as $0."""
    from src.core.paths import client_paths
    path = client_paths(demo_copy)["data"] / "ga4_export.csv"
    raw = pd.read_csv(path, dtype=str)
    raw.loc[[10, 20], "purchaseRevenue"] = None
    raw.to_csv(path, index=False)
    details = _issues(demo_copy).query("check == 'File structure'")["detail"]
    assert details.str.contains("blank value(s) in revenue (2)", regex=False).any()


def test_no_ad_files_gives_a_plain_message(demo_copy):
    from src.core.paths import client_paths
    for f in client_paths(demo_copy)["data"].glob("*_ads_export.csv"):
        f.unlink()
    tables, report = load_client(demo_copy)
    summary, issues = run_checks(tables, report)                    # must not crash
    assert summary.iloc[0]["check"] == "Required files" and summary.iloc[0]["status"] == "fail"
    assert issues["detail"].str.contains("No ad-platform file").any()


def test_issue_without_automatic_fix_can_be_kept_as_is(monkeypatch):
    from src.data_ops.fixes import ask
    answers = iter(["y", "n"])                         # "y" isn't offered (no fix to approve), "n" is
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    proposal = {"platform": "events", "campaign": "", "date": "2025-01-01", "problem": "listed twice",
                "action": "none", "reason": "No automatic fix for this yet."}
    assert ask(proposal, 1, 1) == "rejected"


def test_acknowledged_promotion_duplicate_no_longer_blocks_publishing(demo_copy):
    from src.core.paths import client_paths
    from src.core.profiles import load_profile
    from src.data_ops.fixes import save_decision, suggest_fix
    from src.data_ops.pipeline import publish

    path = client_paths(demo_copy)["data"] / "promotions_export.csv"
    promos = pd.read_csv(path)
    pd.concat([promos, promos.iloc[[0]]]).to_csv(path, index=False)
    published, waiting = publish(demo_copy)
    assert not published and [i["check"] for i in waiting] == ["Events"]

    tables, report = load_client(demo_copy)
    rules = load_rules(demo_copy)
    issue = waiting[0]
    save_decision(demo_copy, rules, suggest_fix(issue, tables["ads_daily"], load_profile(demo_copy)), "rejected")
    assert publish(demo_copy)[0]


def test_removed_optional_input_stops_being_used(demo_copy):
    from src.core.paths import client_paths
    from src.data_ops.pipeline import publish

    (client_paths(demo_copy)["data"] / "promotions_export.csv").unlink()
    assert (client_paths(demo_copy)["standard"] / "marketing_events.csv").exists()
    assert publish(demo_copy)[0]
    assert not (client_paths(demo_copy)["standard"] / "marketing_events.csv").exists()


@pytest.mark.parametrize("method, expected", [
    ("conversion lift (10% audience holdout)", "holdout"),
    ("Geo holdout, 20 DMAs", "holdout"),
    ("Budget increase +50% for 3 weeks", "budget_change"),
    ("Q3 study", None),
])
def test_test_type_is_suggested_from_the_method(method, expected):
    from src.data_ops.fixes import suggest_test_type
    assert suggest_test_type(method) == expected


def test_confirmed_holdout_gets_its_type_and_spend_change(demo_copy):
    from src.data_ops.fixes import apply_all_fixes
    tables, _ = load_client(demo_copy)
    tests = apply_all_fixes(tables, load_rules(demo_copy))["lift_tests"].set_index("test_id")
    assert tests.at["LT-002", "test_type"] == "holdout"                # confirmed (see conftest)
    assert tests.at["LT-002", "spend_change"] == -tests.at["LT-002", "spend_in_test"]


def test_budget_change_without_spend_change_is_flagged(demo_copy):
    from src.core.paths import client_paths
    path = client_paths(demo_copy)["data"] / "lift_tests_export.csv"
    raw = pd.read_csv(path)
    raw.loc[0, ["Test type", "Spend change", "KPI"]] = ["Budget change", None, "Revenue"]
    raw.to_csv(path, index=False)
    details = _issues(demo_copy).query("check == 'Lift tests'")["detail"]
    assert details.str.contains("needs its spend change").any()
    assert details.str.contains("target 'Revenue' isn't one TrueMix knows").any()
