"""Data reliability, phase 3: the readiness gate every model passes before it fits (src/measurement/readiness.py).
Each test breaks a copy of the demo in one way and checks the gate names it, with a fix."""

import pandas as pd
import pytest

from src.core.errors import UserError
from src.core.tables import load_table, save_table
from src.measurement import readiness


def _tables(client):
    return load_table(client, "ads_daily"), load_table(client, "site_daily")


def _status(table, check):
    return table.set_index("check").loc[check, "status"]


def test_the_demo_is_ready_and_the_warnings_match_the_trust_check(demo_copy):
    table = readiness.gate(demo_copy, "revenue")
    assert (table["status"] != "fail").all()
    assert _status(table, "Spend barely varies") == "warn"
    flagged = {part.split(":")[0] for part in table.set_index("check").loc["Spend barely varies", "example"].split("; ")}
    assert flagged == {"PMax Shopping", "Prospecting Broad", "Search Brand", "Search NonBrand"}   # trust: amber
    assert set(load_table(demo_copy, "readiness")["check"]) == set(table["check"])               # saved


def test_missing_sales_days_stop_every_model(demo_copy):
    from src.measurement import regression
    ads, site = _tables(demo_copy)
    save_table(site[~site["date"].between("2025-03-03", "2025-03-05")], demo_copy, "site_daily")
    with pytest.raises(UserError, match=r"Sales days missing: 2025-03-03 to 2025-03-05 \(3 days\)[\s\S]*Fix: Add"):
        regression.fit(demo_copy, "revenue")


def test_a_week_without_any_ad_data_fails(demo_copy):
    ads, site = _tables(demo_copy)
    ads = ads[~ads["date"].between("2025-06-02", "2025-06-08")]          # a Monday-Sunday week, every platform
    table = readiness.assess(ads, site, "revenue")
    assert _status(table, "Weeks with no ad data") == "fail"
    assert table.set_index("check").loc["Weeks with no ad data", "example"] == "week of 2 Jun 2025"


@pytest.mark.parametrize("days, expected", [(10, "fail"), (5, "pass")])
def test_spend_at_zero_while_the_campaign_still_delivers(demo_copy, days, expected):
    ads, site = _tables(demo_copy)
    broken = (ads["campaign"] == "Search_Brand") & ads["date"].between("2025-04-01", pd.Timestamp("2025-04-01")
                                                                       + pd.Timedelta(days=days - 1))
    ads.loc[broken, "spend"] = 0                                        # impressions and clicks keep coming
    assert _status(readiness.assess(ads, site, "revenue"), "Spend at zero while ads ran") == expected


def test_a_real_pause_is_not_a_broken_cost_column(demo_copy):
    ads, site = _tables(demo_copy)
    paused = (ads["campaign"] == "Search_Brand") & ads["date"].between("2025-04-01", "2025-04-30")
    ads.loc[paused, ["spend", "impressions", "clicks"]] = 0
    assert _status(readiness.assess(ads, site, "revenue"), "Spend at zero while ads ran") == "pass"


def test_sales_at_zero_while_visits_continue(demo_copy):
    ads, site = _tables(demo_copy)
    site.loc[site["date"].between("2025-09-10", "2025-09-13"), "revenue"] = 0     # sessions unchanged
    table = readiness.assess(ads, site, "revenue")
    assert _status(table, "Sales at zero, visits continue") == "fail"
    assert "2025-09-10 to 2025-09-13 (4 days)" in table.set_index("check").loc["Sales at zero, visits continue", "example"]


def test_amounts_not_converted_fail(demo_copy):
    ads, site = _tables(demo_copy)
    dq = pd.DataFrame([{"check": "Currency and units", "status": "fail", "issues": 2, "what_it_checks": ""}])
    assert _status(readiness.assess(ads, site, "revenue", dq_report=dq), "Amounts not converted") == "fail"


def test_duplicate_rows_fail(demo_copy):
    ads, site = _tables(demo_copy)
    ads = pd.concat([ads, ads.iloc[[10]]], ignore_index=True)
    table = readiness.assess(ads, site, "revenue")
    assert _status(table, "Duplicate rows") == "fail" and table.set_index("check").loc["Duplicate rows", "rows"] == 1


def test_short_history_and_moving_together_are_warnings(demo_copy):
    ads, site = _tables(demo_copy)
    short = readiness.assess(ads, site, "revenue", chosen=(pd.Timestamp("2025-12-01"), None))
    assert _status(short, "Short history") == "warn"
    twin = ads[ads["campaign"] == "Search_NonBrand"].assign(campaign="Search_Twin", spend=lambda d: d["spend"] * 0.5)
    table = readiness.assess(pd.concat([ads, twin], ignore_index=True), site, "revenue")
    assert _status(table, "Channels move together") == "warn"
    assert "Search_NonBrand and Search_Twin: 1.00" in table.set_index("check").loc["Channels move together", "example"]
    assert (table["status"] != "fail").all()


def test_a_sales_file_copied_from_platform_conversions_is_flagged(demo_copy):
    ads, site = _tables(demo_copy)
    claimed = ads.groupby("date")["conv_value"].sum()
    site["revenue"] = site["date"].map(claimed).to_numpy()
    assert _status(readiness.assess(ads, site, "revenue"), "Sales look like platform conversions") == "warn"


def test_a_failing_check_is_saved_with_its_fix_and_stops_the_fit(demo_copy):
    ads, site = _tables(demo_copy)
    save_table(pd.concat([ads, ads.iloc[[10]]], ignore_index=True), demo_copy, "ads_daily")
    with pytest.raises(UserError, match="Duplicate rows"):
        readiness.require(demo_copy, "revenue")
    saved = load_table(demo_copy, "readiness").set_index("check")
    assert saved.loc["Duplicate rows", "status"] == "fail" and "approve the duplicate fix" in saved.loc["Duplicate rows", "fix"]
