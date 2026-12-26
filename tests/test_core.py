"""The contracts: tables missing a required column are refused."""

import pandas as pd
import pytest

from src.core.tables import save_rows, save_table


def test_save_table_refuses_missing_column(demo_copy):
    ads = pd.DataFrame({"date": ["2025-01-01"], "platform": ["google_ads"], "campaign": ["x"], "spend": [1.0]})
    with pytest.raises(ValueError, match="missing required column"):
        save_table(ads, demo_copy, "ads_daily")


def test_save_rows_refuses_result_without_target(demo_copy):
    """A model that forgets `target` must be stopped, even when the saved file already has that column."""
    row = {"model": "m", "target": "revenue", "platform": "p", "campaign": "c", "roi": 1.0, "roi_low": 0.5,
           "roi_high": 2.0, "mroi": 1.0, "mroi_low": 0.5, "mroi_high": 2.0, "mroi_spend_level": 100.0, "range_type": "90% test range",
           "contribution": 1.0, "adstock_decay": 0.1, "saturation": "none"}
    save_rows(pd.DataFrame([row]), demo_copy, "model_results")
    without_target = {k: v for k, v in row.items() if k != "target"}
    with pytest.raises(ValueError, match="target"):
        save_rows(pd.DataFrame([without_target]), demo_copy, "model_results")


def test_save_rows_keeps_other_targets(demo_copy):
    row = {"model": "m", "platform": "p", "campaign": "c", "roi": 1.0, "roi_low": 0.5, "roi_high": 2.0,
           "mroi": 1.0, "mroi_low": 0.5, "mroi_high": 2.0, "mroi_spend_level": 100.0, "range_type": "90% test range",
           "contribution": 1.0, "adstock_decay": 0.1, "saturation": "none"}
    save_rows(pd.DataFrame([{**row, "target": "revenue"}]), demo_copy, "model_results")
    save_rows(pd.DataFrame([{**row, "target": "transactions"}]), demo_copy, "model_results")
    saved = pd.read_csv(save_rows(pd.DataFrame([{**row, "target": "revenue", "roi": 9.0}]),
                                  demo_copy, "model_results"))
    assert sorted(saved["target"]) == ["revenue", "transactions"]
    assert saved.loc[saved["target"] == "revenue", "roi"].item() == 9.0


def test_fingerprint_ignores_line_endings_but_not_content(demo_copy):
    """The same data must get the same fingerprint on Windows (CRLF) and Linux (LF, e.g. the hosted app)."""
    from src.core.paths import client_paths
    from src.core.tables import data_version

    path = client_paths(demo_copy)["standard"] / "site_daily.csv"
    lf = path.read_bytes().replace(b"\r\n", b"\n")
    path.write_bytes(lf.replace(b"\n", b"\r\n"))
    windows = data_version(demo_copy)
    path.write_bytes(lf)
    assert data_version(demo_copy) == windows
    path.write_bytes(lf.replace(b"revenue", b"revenue ", 1))
    assert data_version(demo_copy) != windows


def test_fingerprint_follows_the_business_profile(demo_copy, tmp_path, monkeypatch):
    import json
    import src.core.profiles as profiles
    from src.core.tables import data_version

    before = data_version(demo_copy)
    profile = json.loads((profiles.PROFILES_DIR / "ecommerce.json").read_text())
    profile["holidays"].append({"name": "summer_sale", "month": 7, "first_day": 1, "last_day": 7})
    (tmp_path / "ecommerce.json").write_text(json.dumps(profile))
    monkeypatch.setattr(profiles, "PROFILES_DIR", tmp_path)
    assert data_version(demo_copy) != before


def test_demo_campaigns_get_the_intended_channel_types():
    import json
    import src.core.profiles as profiles
    profile = json.loads((profiles.PROFILES_DIR / "ecommerce.json").read_text())
    expected = {("Search_Brand", "google_ads"): ("paid_search", "concave"),
                ("Search_NonBrand", "google_ads"): ("paid_search", "concave"),
                ("PMax_Shopping", "google_ads"): ("shopping", "concave"),
                ("Retargeting_DPA", "meta_ads"): ("retargeting", "concave"),
                ("YouTube_Awareness", "google_ads"): ("paid_video", "s_allowed"),
                ("Prospecting_Broad", "meta_ads"): ("prospecting", "s_allowed"),
                ("Awareness_Spark", "tiktok_ads"): ("awareness", "s_allowed"),
                ("Q4_Push", "tiktok_ads"): ("awareness", "s_allowed"),          # no keyword: platform default
                ("Something", "new_platform"): ("other", "neutral")}
    for (campaign, platform), (kind, group) in expected.items():
        assert profiles.channel_type(campaign, platform, profile) == kind
        assert profiles.shape_group(campaign, platform, profile) == group
    assert profile["model3_priors"]["roi"] == {**profile["model3_priors"]["roi"], "mu": 0.2, "sigma": 0.9}
