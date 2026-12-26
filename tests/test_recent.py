"""Data reliability, phase 4: unfinished recent days (src/data_ops/recent.py) are left out of the models by default,
shown, and can be used anyway. Small made-up files, plus a copy of the demo client."""

from zoneinfo import ZoneInfo

import pandas as pd

from src.data_ops import recent
from src.data_ops.load_data import load_folder

CHICAGO = ZoneInfo("America/Chicago")
HEADER = "Day,Campaign,Cost,Impr.,Clicks,Conversions,Conv. value,_pulled_at"


def _export(folder, name, last_day, pulled, days=10):
    days = pd.date_range(end=last_day, periods=days).strftime("%Y-%m-%d")
    rows = [f"{d},Search,100,1000,50,5,500,{pulled}" for d in days]
    (folder / name).write_bytes(("\n".join([HEADER, *rows]) + "\n").encode())


def test_a_day_pulled_before_it_ended_is_unfinished(tmp_path):
    # 1 Dec ends at 06:00 UTC on 2 Dec in Chicago; a pull at 15:00 UTC on 1 Dec is mid-afternoon there
    _export(tmp_path, "google_ads.csv", "2026-12-01", "2026-12-01T15:00:00Z")
    tables, _ = load_folder(tmp_path, tz=CHICAGO)
    found = tables["incomplete_days"]
    assert found["date"].tolist() == [pd.Timestamp("2026-12-01")]          # 30 Nov had ended: complete
    assert "pulled at 09:00 on 01 Dec 2026 (local time), before the day ended" in found["reason"].iloc[0]


def test_a_pull_after_the_day_ended_is_complete(tmp_path):
    _export(tmp_path, "google_ads.csv", "2026-12-01", "2026-12-02T07:00:00Z")
    tables, _ = load_folder(tmp_path, tz=CHICAGO)
    assert tables["incomplete_days"].empty


def test_a_later_complete_pull_settles_the_day(tmp_path):
    """The early pull is replaced by a newer one (phase 1: newest pull wins), so the day is no longer unfinished."""
    _export(tmp_path, "google_ads_early.csv", "2026-12-01", "2026-12-01T15:00:00Z")
    _export(tmp_path, "google_ads_later.csv", "2026-12-01", "2026-12-03T07:00:00Z", days=3)
    tables, _ = load_folder(tmp_path, tz=CHICAGO)
    assert tables["incomplete_days"].empty


def _ga4(client, change):
    """Edit the copy's raw GA4 export: change(df) with columns date (YYYYMMDD text), sessions, ..., purchaseRevenue."""
    from src.core.paths import client_paths
    path = client_paths(client)["data"] / "ga4_export.csv"
    df = pd.read_csv(path, dtype={"date": str})
    change(df)
    df.to_csv(path, index=False)


def test_sales_still_coming_in_are_found_only_at_the_end(demo_copy):
    from src.data_ops.load_data import load_client
    def change(df):
        df.loc[df.index[-1], "purchaseRevenue"] *= 0.1       # the last day: a tenth so far (it's a big pre-Black Friday day)
        df.loc[df.index[300], "purchaseRevenue"] *= 0.1      # a dip in the middle: never touched here
    _ga4(demo_copy, change)
    tables, _ = load_client(demo_copy)
    found = tables["incomplete_days"]
    assert found["date"].tolist() == [pd.Timestamp("2026-11-24")]
    assert "revenue so far is" in found["reason"].iloc[0] and "probably still coming in" in found["reason"].iloc[0]


def test_a_quiet_day_with_low_spend_too_is_not_called_unfinished():
    days = pd.date_range("2026-01-01", periods=70)
    site = pd.DataFrame({"date": days, "platform": "ga4", "revenue": 1000.0, "transactions": 10.0})
    ads = pd.DataFrame({"date": days, "platform": "google_ads", "campaign": "A", "spend": 100.0})
    site.loc[site.index[-1], "revenue"] = 200.0
    assert len(recent.still_arriving(site, ads)) == 1                     # spend normal: sales still coming in
    ads.loc[ads.index[-1], "spend"] = 20.0
    assert recent.still_arriving(site, ads) == []                          # spend fell too: a real quiet day


def test_the_models_leave_unfinished_days_out_unless_told_otherwise(demo_copy):
    from src.app.data_health import save_use_incomplete
    from src.core.tables import data_version, load_table
    from src.data_ops.pipeline import publish
    from src.measurement import readiness
    from src.measurement.prepare import build_inputs
    def change(df):
        df.loc[df.index[-3:], "purchaseRevenue"] = 0          # the last 3 days: 0 so far, visits continue
    _ga4(demo_copy, change)
    assert publish(demo_copy)[0]
    assert len(load_table(demo_copy, "incomplete_days")) == 3
    gate = readiness.gate(demo_copy, "revenue").set_index("check")
    assert gate.loc["Sales at zero, visits continue", "status"] == "pass"    # left out, so not a "tracking outage"
    assert gate.loc["Recent days left out", "status"] == "warn" and gate.loc["Recent days left out", "rows"] == 3
    assert build_inputs(demo_copy, "revenue")["dates"][-1] == pd.Timestamp("2026-11-21")

    before = data_version(demo_copy)
    save_use_incomplete(demo_copy, True)                       # "Use them anyway"
    assert data_version(demo_copy) != before                   # results made without them are now out of date
    gate = readiness.gate(demo_copy, "revenue").set_index("check")
    assert gate.loc["Sales at zero, visits continue", "status"] == "fail"    # and then the zeros count
    assert "Recent days used anyway" in gate.index
    save_use_incomplete(demo_copy, False)
    assert data_version(demo_copy) == before


def test_completed_days_clear_the_table(demo_copy):
    from src.core.paths import client_paths
    from src.data_ops.pipeline import publish
    full = {}
    def early(df):
        full["value"] = df.loc[df.index[-1], "purchaseRevenue"]
        df.loc[df.index[-1], "purchaseRevenue"] = 0                 # pulled while the day's sales were still coming in
    _ga4(demo_copy, early)
    publish(demo_copy)
    path = client_paths(demo_copy)["standard"] / "incomplete_days.csv"
    assert path.exists()
    _ga4(demo_copy, lambda df: df.__setitem__("purchaseRevenue", df["purchaseRevenue"].where(df.index < len(df) - 1,
                                                                                             full["value"])))
    publish(demo_copy)
    assert not path.exists()                                   # a later export completed the day
