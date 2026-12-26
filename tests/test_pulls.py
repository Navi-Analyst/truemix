"""Data reliability, phase 1: overlapping and re-pulled exports (src/data_ops/pulls.py).
Small made-up Google Ads files in a temporary folder; nothing here touches a real client."""

import pandas as pd
import pytest

from src.data_ops import pulls
from src.data_ops.load_data import load_folder

HEADER = "Day,Campaign,Cost,Impr.,Clicks,Conversions,Conv. value"


def _export(folder, name, days, cost=100.0, pulled=None, campaign="Search"):
    """A tiny Google Ads export: one row per day, the same cost every day. pulled = a '_pulled_at' column."""
    head = HEADER + (",_pulled_at" if pulled else "")
    rows = [f"{d},{campaign},{cost},1000,50,5,500" + (f",{pulled}" if pulled else "")
            for d in pd.date_range(*days).strftime("%Y-%m-%d")]
    path = folder / name
    path.write_bytes(("\n".join([head, *rows]) + "\n").encode())
    return path


def _ads(folder, **kw):
    tables, report = load_folder(folder, **kw)
    return tables["ads_daily"].set_index("date")["spend"].sort_index(), report.set_index("file")


def test_newest_pull_wins_and_the_restated_days_are_counted(tmp_path):
    _export(tmp_path, "google_old.csv", ("2026-11-01", "2026-11-30"), 100, pulled="2026-12-01T06:00:00Z")
    _export(tmp_path, "google_new.csv", ("2026-11-24", "2026-12-07"), 120, pulled="2026-12-08T06:00:00Z")
    spend, report = _ads(tmp_path)
    assert len(spend) == 37 and spend.index.is_unique             # 1 Nov - 7 Dec, each day once
    assert (spend[:"2026-11-23"] == 100).all() and (spend["2026-11-24":] == 120).all()
    assert report.loc["google_old.csv", "rows_replaced"] == 7 and report.loc["google_old.csv", "days_restated"] == 7
    assert report.loc["google_new.csv", "rows_replaced"] == 0
    assert set(report["pulled_from"]) == {"file"}


def test_a_backfill_loaded_later_does_not_override_newer_data(tmp_path):
    """The classic trap: an OLD export (pulled in November) is uploaded after a newer one. Its pull time,
    not the order the files arrived in, decides: the newer numbers stay."""
    _export(tmp_path, "google_recent.csv", ("2026-11-15", "2026-11-30"), 120, pulled="2026-12-01T06:00:00Z")
    _export(tmp_path, "google_backfill.csv", ("2026-10-01", "2026-11-20"), 100, pulled="2026-11-21T06:00:00Z")
    spend, report = _ads(tmp_path)
    assert (spend["2026-11-15":] == 120).all() and (spend[:"2026-11-14"] == 100).all()
    assert report.loc["google_backfill.csv", "rows_replaced"] == 6


def test_an_overlap_with_the_same_numbers_is_not_called_a_restatement(tmp_path):
    _export(tmp_path, "google_a.csv", ("2026-11-01", "2026-11-10"), 100, pulled="2026-11-11")
    _export(tmp_path, "google_b.csv", ("2026-11-05", "2026-11-20"), 100, pulled="2026-11-21")
    spend, report = _ads(tmp_path)
    assert len(spend) == 20
    assert report.loc["google_a.csv", "rows_overlap"] == 6 and report.loc["google_a.csv", "rows_replaced"] == 0
    s = pulls.summary(report.reset_index())
    assert s["overlap"] == 6 and s["replaced"] == 0 and s["days_restated"] == 0


def test_loading_again_gives_the_same_answer(tmp_path):
    """Idempotent: a refresh run twice (or the same files loaded again) changes nothing; the first-seen
    guess is remembered in data/_files.json."""
    _export(tmp_path, "google_a.csv", ("2026-11-01", "2026-11-10"), 100)
    first, r1 = _ads(tmp_path, remember=True)
    assert (tmp_path / pulls.REGISTER).exists() and r1.loc["google_a.csv", "pulled_from"] == pulls.GUESSED
    second, r2 = _ads(tmp_path, remember=True)
    pd.testing.assert_series_equal(first, second)
    assert r1.loc["google_a.csv", "pulled_at"] == r2.loc["google_a.csv", "pulled_at"]


def test_the_same_content_under_two_names_is_loaded_once(tmp_path):
    path = _export(tmp_path, "google_a.csv", ("2026-11-01", "2026-11-10"), 100)
    (tmp_path / "google_a_copy.csv").write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))   # Excel-style line ends
    spend, report = _ads(tmp_path)
    assert len(spend) == 10
    assert report.loc["google_a_copy.csv", "status"] == "skipped: same content as google_a.csv"
    assert pulls.summary(report.reset_index())["copies_skipped"] == 1


def test_same_file_duplicates_are_still_left_for_the_duplicate_check(tmp_path):
    """Newest-pull-wins only compares DIFFERENT pulls; a file that repeats a day keeps both rows, so the
    existing check (identical copy -> fixed automatically; different numbers -> a person decides) still sees it."""
    path = _export(tmp_path, "google_a.csv", ("2026-11-01", "2026-11-03"), 100)
    with path.open("a", newline="\n") as f:
        f.write("2026-11-02,Search,150,1000,50,5,500\n")
    tables, _ = load_folder(tmp_path)
    from src.data_ops.checks import check_duplicates
    found = check_duplicates(tables["ads_daily"])
    assert len(found) == 1 and "different numbers" in found[0]["detail"]


@pytest.mark.parametrize("name, last, expected", [
    ("google_2026-12-01.csv", "2026-11-30", "2026-12-01"),
    ("google_20261201.csv", "2026-11-30", "2026-12-01"),
    ("google_2026_12_01_v2.csv", "2026-12-01", "2026-12-01"),
    ("google_2026-11-01.csv", "2026-11-30", None),     # a date BEFORE the data ends is the start of the range, not the pull
    ("google_export.csv", "2026-11-30", None),
    ("google_2026-13-45.csv", "2026-11-30", None),
])
def test_a_date_in_the_file_name_counts_as_the_pull_date_only_when_it_can_be(name, last, expected):
    found = pulls.time_in_name(name, pd.Timestamp(last))
    assert (found is None and expected is None) or found == pulls.from_local(expected)   # local midnight, in UTC


def test_pull_time_order_file_then_user_then_name_then_first_seen(tmp_path):
    register = {"abc": {"file": "x.csv", "pulled_at": "2026-12-03 00:00:00", "how": "user"}}
    when = pd.Timestamp("2026-12-21 10:00")
    last = pd.Timestamp("2026-11-30")
    assert pulls.pull_time("g_2026-12-02.csv", "abc", pd.Timestamp("2026-12-04"), last, register, False, when)[1] == "file"
    assert pulls.pull_time("g_2026-12-02.csv", "abc", None, last, register, False, when) == (pd.Timestamp("2026-12-03"), "user")
    assert pulls.pull_time("g_2026-12-02.csv", "new", None, last, register, False, when) == (pulls.from_local("2026-12-02"), "name")
    assert pulls.pull_time("g.csv", "new", None, last, register, True, when) == (when, pulls.GUESSED)
    assert register["new"]["how"] == pulls.GUESSED                 # remembered for next time


def test_a_pull_date_entered_on_upload_beats_the_guess(tmp_path):
    old = _export(tmp_path, "google_old.csv", ("2026-10-01", "2026-11-20"), 100)
    _export(tmp_path, "google_new.csv", ("2026-11-15", "2026-11-30"), 120)
    pulls.remember(tmp_path, old.read_bytes(), old.name, "2026-11-21", "user")
    pulls.remember(tmp_path, (tmp_path / "google_new.csv").read_bytes(), "google_new.csv", "2026-12-01", "user")
    spend, report = _ads(tmp_path, remember=True)
    assert (spend["2026-11-15":] == 120).all()
    assert report.loc["google_old.csv", "pulled_from"] == "user"
    assert pulls.guessed_and_matters(report.reset_index()).empty


def test_a_guessed_pull_time_is_flagged_only_where_it_decides_something(tmp_path):
    _export(tmp_path, "google_a.csv", ("2026-11-01", "2026-11-10"), 100)
    _, report = _ads(tmp_path)
    assert pulls.guessed_and_matters(report.reset_index()).empty       # one file per source: nothing competes
    _export(tmp_path, "google_b.csv", ("2026-11-05", "2026-11-20"), 120)
    _, report = _ads(tmp_path)
    assert set(pulls.guessed_and_matters(report.reset_index())["file"]) == {"google_a.csv", "google_b.csv"}


def test_two_ad_accounts_with_the_same_campaign_name_are_kept_apart():
    """An 'account' column (when an export has one) is part of the key: both accounts' rows are kept,
    and the duplicate check doesn't call them duplicates."""
    from src.data_ops.checks import check_duplicates
    df = pd.DataFrame({"date": pd.to_datetime(["2026-11-01"] * 3), "platform": "google_ads",
                       "account": ["111", "222", "111"], "campaign": "Search", "spend": [10.0, 20.0, 11.0],
                       "impressions": 1, "clicks": 1, "conversions": 0, "conv_value": 0,
                       "_file": ["a.csv", "a.csv", "b.csv"],
                       "_pulled_at": pd.to_datetime(["2026-11-02", "2026-11-02", "2026-11-03"])})
    kept, aside = pulls.newest_pull_wins(df, "ads_daily")
    assert sorted(kept["spend"]) == [11.0, 20.0] and aside["restated"].tolist() == [True]
    assert check_duplicates(kept.drop(columns=["_file", "_pulled_at"])) == []


def test_the_demo_data_and_its_fingerprint_are_unchanged(demo_copy):
    """Phase 1 must not move the demo's numbers: the published tables, and so data_version (which every saved
    model result is checked against), stay exactly as before."""
    from src.core.tables import data_version
    from src.data_ops.pipeline import publish
    before = data_version(demo_copy)
    assert publish(demo_copy)[0]
    assert data_version(demo_copy) == before


def _recent_google_rows(client, factor):
    """The demo's last 10 days of Google Ads, with Cost multiplied by `factor` (as a platform restatement would)."""
    from src.core.paths import client_paths
    raw = pd.read_csv(client_paths(client)["data"] / "google_ads_export.csv")
    last = sorted(raw["Day"].unique())[-10:]
    part = raw[raw["Day"].isin(last)].copy()
    part["Cost"] = (part["Cost"] * factor).round(2)
    return part.to_csv(index=False).encode(), len(part)


def test_upload_preview_says_a_newer_export_restates_days(demo_copy):
    from src.app.run import effect_notes, inspect_upload
    data, rows = _recent_google_rows(demo_copy, 1.1)
    p = inspect_upload(demo_copy, "google_ads_update.csv", data)
    assert p["ok"] and p["effect"]["restates_days"] == 10 and p["effect"]["restates_rows"] == rows
    notes = " ".join(effect_notes(p["effect"]))
    assert "newer numbers for 10 day(s)" in notes and "counted as now" in notes


def test_an_old_export_entered_with_its_real_date_keeps_the_newer_numbers(demo_copy):
    from src.app.run import effect_notes, inspect_upload, save_upload
    from src.core.paths import client_paths
    data, _ = _recent_google_rows(demo_copy, 0.9)
    folder = client_paths(demo_copy)["data"]
    for f in folder.glob("*.csv"):                         # the client's files were pulled recently...
        pulls.remember(folder, f.read_bytes(), f.name, "2026-12-01", "user")
    old = pd.Timestamp("2026-11-25 23:59")                 # ...this export a week earlier (UTC, as stored)
    p = inspect_upload(demo_copy, "google_ads_old.csv", data, pulled=old)
    assert p["effect"]["older_days"] == 10 and p["effect"]["restates_days"] == 0
    assert "the newer numbers stay" in " ".join(effect_notes(p["effect"]))
    save_upload(demo_copy, "google_ads_old.csv", data, pulled=old)
    entry = pulls.read_register(folder)[pulls.content_hash(data)]
    assert entry["how"] == "user" and pd.Timestamp(entry["pulled_at"]) == old


def test_an_identical_upload_is_recognised_as_nothing_new(demo_copy):
    from src.app.run import effect_notes, inspect_upload
    from src.core.paths import client_paths
    data = (client_paths(demo_copy)["data"] / "meta_ads_export.csv").read_bytes()
    p = inspect_upload(demo_copy, "meta_ads_again.csv", data)
    assert p["effect"] == {"copy_of": "meta_ads_export.csv"}
    assert "nothing new" in effect_notes(p["effect"])[0]
