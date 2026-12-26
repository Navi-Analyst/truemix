"""Data reliability, phase 2: units (micros) and currency (src/data_ops/units.py).
Small made-up files in a temporary folder, plus a copy of the demo client; no real client is touched."""

import json

import pandas as pd
import pytest

from src.data_ops import units
from src.data_ops.checks import run_checks
from src.data_ops.load_data import load_folder

API = "segments.date,customer.id,customer.currency_code,campaign.name,metrics.cost_micros,metrics.impressions,metrics.clicks"


def _api_export(folder, days, currency="EUR", micros=12_500_000, name="google_ads_api.csv"):
    """A Google Ads API-style export: cost in micros (12,500,000 = 12.50), one campaign, one row per day."""
    rows = [f"{d},123-456,{currency},Search,{micros},1000,50" for d in pd.date_range(*days).strftime("%Y-%m-%d")]
    (folder / name).write_bytes(("\n".join([API, *rows]) + "\n").encode())


def _rates(folder, days, pair=("EUR", "USD"), rate=1.10, name="fx_rates.csv"):
    rows = [f"{d},{pair[0]},{pair[1]},{rate}" for d in pd.date_range(*days).strftime("%Y-%m-%d")]
    (folder / name).write_bytes(("\n".join(["Date,From,To,Rate", *rows]) + "\n").encode())


def _load(folder, **kw):
    tables, report = load_folder(folder, **kw)
    return tables["ads_daily"].set_index("date").sort_index(), report.set_index("file")


def test_micros_are_divided_only_in_the_cost_column(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-03"), currency="USD")
    ads, report = _load(tmp_path)
    assert (ads["spend"] == 12.5).all()                     # 12,500,000 micros = 12.50
    assert (ads["impressions"] == 1000).all() and (ads["clicks"] == 50).all()   # counts untouched
    assert report.loc["google_ads_api.csv", "units"] == "metrics.cost_micros ÷ 1,000,000"
    assert (ads["account"] == "123-456").all()


def test_amounts_are_converted_at_each_days_rate(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-03"))
    (tmp_path / "fx_rates.csv").write_bytes(b"Date,From,To,Rate\n2026-11-01,EUR,USD,1.10\n"
                                            b"2026-11-02,EUR,USD,1.20\n2026-11-03,EUR,USD,1.00\n")
    ads, report = _load(tmp_path)
    assert ads["spend"].round(4).tolist() == [13.75, 15.0, 12.5]
    assert "currency" not in ads.columns
    assert report.loc["google_ads_api.csv", "currency"] == "EUR → USD"
    assert run_checks(*load_folder(tmp_path))[0].set_index("check").loc["Currency and units", "status"] == "pass"


def test_the_reverse_rate_is_used_exactly(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-02"))
    _rates(tmp_path, ("2026-11-01", "2026-11-02"), pair=("USD", "EUR"), rate=0.8)     # 1 USD = 0.8 EUR
    ads, _ = _load(tmp_path)
    assert ads["spend"].round(6).tolist() == [15.625, 15.625]                           # 12.50 / 0.8


def test_a_missing_rate_is_never_guessed_and_fails_the_check(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-10"))
    _rates(tmp_path, ("2026-11-01", "2026-11-07"))           # the last 3 days have no rate (e.g. a weekend)
    ads, report = _load(tmp_path)
    assert (ads.loc["2026-11-08":, "spend"] == 12.5).all()  # left as it was, not converted with a nearby rate
    assert (ads.loc[:"2026-11-07", "spend"].round(4) == 13.75).all()
    summary, issues = run_checks(*load_folder(tmp_path))
    assert summary.set_index("check").loc["Currency and units", "status"] == "fail"
    text = issues[issues["check"] == "Currency and units"]["detail"].iloc[0]
    assert "no EUR → USD exchange rate for 3 day(s) (2026-11-08 to 2026-11-10)" in text and "never guesses" in text


def test_a_currency_that_isnt_a_code_is_reported(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-02"), currency="Euro")
    _, issues = run_checks(*load_folder(tmp_path))
    assert "'EURO' isn't a 3-letter currency code" in issues[issues["check"] == "Currency and units"]["detail"].iloc[0]


def test_a_micros_column_the_mapping_doesnt_divide_is_flagged(tmp_path):
    mappings = tmp_path / "mappings"
    mappings.mkdir()
    (mappings / "x.json").write_text(json.dumps({
        "platform": "x_ads", "kind": "ads", "file_name_hints": ["x_ads"], "date_format": "%Y-%m-%d",
        "columns": {"day": "date", "campaign": "campaign", "cost_micros": "spend", "impressions": "impressions",
                    "clicks": "clicks"}}))
    data = tmp_path / "data"
    data.mkdir()
    (data / "x_ads.csv").write_bytes(b"day,campaign,cost_micros,impressions,clicks\n2026-11-01,A,5000000,10,1\n")
    summary, issues = run_checks(*load_folder(data, mappings_dir=mappings))
    assert summary.set_index("check").loc["Currency and units", "status"] == "fail"
    assert "looks like it's in micros" in issues[issues["check"] == "Currency and units"]["detail"].iloc[0]


def test_the_reporting_currency_comes_from_the_settings(tmp_path):
    _api_export(tmp_path, ("2026-11-01", "2026-11-02"), currency="USD")
    _rates(tmp_path, ("2026-11-01", "2026-11-02"), pair=("EUR", "USD"), rate=1.25)
    ads, report = _load(tmp_path, currency="EUR")            # USD rows -> EUR via the reverse of EUR -> USD
    assert ads["spend"].round(6).tolist() == [10.0, 10.0]
    assert report.loc["google_ads_api.csv", "currency"] == "USD → EUR"


def test_missing_rates_block_publishing_and_cant_be_kept_as_is(demo_copy):
    from src.core.paths import client_paths
    from src.data_ops import fixes
    from src.data_ops.pipeline import publish
    folder = client_paths(demo_copy)["data"]
    _api_export(folder, ("2026-11-01", "2026-11-05"), name="google_ads_api_eur.csv")     # EUR, and no rates at all
    published, undecided = publish(demo_copy)
    assert not published and any(i["check"] == "Currency and units" for i in undecided)
    proposals, _ = fixes.pending(demo_copy)
    assert not any(p["check"] == "Currency and units" for p in proposals)   # nothing to decide: the data must change
    blocker = next(i for i in undecided if i["check"] == "Currency and units")
    rules = fixes.load_rules(demo_copy) + [{"id": fixes.issue_id(blocker), "decision": "rejected", "action": "none"}]
    _, issues = fixes.mark_kept(*run_checks(*fixes.load_client(demo_copy)), rules)
    assert (issues[issues["check"] == "Currency and units"]["decision"] == "open").all()    # a "keep" doesn't count
    _rates(folder, ("2026-11-01", "2026-11-05"))
    assert publish(demo_copy)[0]                                              # rates added: it goes through


def test_saving_the_reporting_currency(demo_copy):
    from src.app.settings import save_currency
    from src.core.errors import UserError
    from src.core.profiles import client_settings
    save_currency(demo_copy, "eur")
    assert client_settings(demo_copy)["currency"] == "EUR"
    save_currency(demo_copy, "USD")
    assert "currency" not in client_settings(demo_copy)
    with pytest.raises(UserError):
        save_currency(demo_copy, "Euro")


def test_the_web_export_still_uses_the_web_mapping(demo_copy):
    from src.data_ops.load_data import load_client
    _, report = load_client(demo_copy)
    google = report.set_index("file").loc["google_ads_export.csv"]
    assert google["missing_columns"] == "" and google["units"] == ""
