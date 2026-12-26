"""
benchmark_conjura.py: run TrueMix's models on real, anonymous online brands (a dev tool, not a module).

Source: Anderson (2024), Conjura MMM dataset, figshare 10.6084/m9.figshare.25314841.v3, CC BY 4.0.
There is NO answer key: this checks crashes, reliability, believable ROIs, stability and agreement.
Plan, written before any run: docs/benchmarks/2026-12-13-conjura-plan.md.

Set-up: save conjura_mmm_data.csv in benchmarks/conjura/source/ (kept on this PC only).
Run from the project folder:  python -m src.benchmark_conjura [--brands 2] [--score] [--fresh]
--fresh: the brands NOT used in the first test, with Model 3's longer run added
         (plan: docs/benchmarks/2026-12-14-conjura-long-plan.md).
Finished runs are skipped, so it can be stopped and restarted; runs that crashed are tried again.
"""

import json
import sys

import numpy as np
import pandas as pd

import src.core.paths as paths
from src.benchmark_heusch import run_models
from src.core.tables import load_table, save_table

ROOT = paths.PROJECT_ROOT / "benchmarks" / "conjura"
SOURCE = ROOT / "source" / "conjura_mmm_data.csv"
SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-13-conjura-results.csv"
CHANNELS = {"GOOGLE_PAID_SEARCH": ("google_ads", "Google_Search_NonBranded"), "GOOGLE_SHOPPING": ("google_ads", "Google_Shopping"),
            "GOOGLE_PMAX": ("google_ads", "Google_PMax"), "GOOGLE_DISPLAY": ("google_ads", "Google_Display"),
            "GOOGLE_VIDEO": ("google_ads", "Google_Video"), "META_FACEBOOK": ("meta_ads", "Meta_Facebook"),
            "META_INSTAGRAM": ("meta_ads", "Meta_Instagram"), "META_OTHER": ("meta_ads", "Meta_Other"),
            "TIKTOK": ("tiktok_ads", "TikTok")}
LIGHT, ALL = ["regression", "ridge"], ["regression", "ridge", "pymc_mmm_uncalibrated"]
RUNS = {"full": ALL, "earlier": ALL, "nopromo": LIGHT}      # earlier = the last 26 weeks removed
MAIN_SHARE = 0.05                                          # a "main" channel has over 5% of spend
FRESH_SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-14-conjura-long-results.csv"
FRESH_RUNS = {"full": ALL + ["pymc_mmm_uncalibrated_long"], "earlier": ALL + ["pymc_mmm_uncalibrated_long"],
              "nopromo": LIGHT}


def chosen_brands(fresh=False):
    """Every brand that meets the plan's rule: {short id: its daily rows}.
    fresh: the second test's rule (2026-12-14 plan): brands NOT chosen by the first rule, with at least
    547 days (so 26 weeks can be removed and a year is left), revenue above 1,000 a day,
    at least 2 main channels and ad spend between 3% and 60% of revenue."""
    data = pd.read_csv(SOURCE, parse_dates=["DATE_DAY"])
    data = data[data["TERRITORY_NAME"] == "All Territories"]
    chosen, fresh_set = {}, {}
    for key, g in data.groupby("MMM_TIMESERIES_ID"):
        g = g.sort_values("DATE_DAY")
        revenue = g["ALL_PURCHASES_ORIGINAL_PRICE"] - g["ALL_PURCHASES_GROSS_DISCOUNT"]
        spend = g[[f"{c}_SPEND" for c in CHANNELS]].fillna(0).sum()
        days = (g["DATE_DAY"].max() - g["DATE_DAY"].min()).days + 1
        main, share = (spend / spend.sum() > MAIN_SHARE).sum(), spend.sum() / revenue.sum()
        if (days >= 730 and days == len(g) and (revenue <= 0).mean() <= 0.01 and revenue.mean() > 5000
                and main >= 3 and 0.03 <= share <= 0.6):
            chosen[key[:8]] = g.assign(REVENUE=revenue)
        elif (days >= 547 and days == len(g) and (revenue <= 0).mean() <= 0.01 and revenue.mean() > 1000
                and main >= 2 and 0.03 <= share <= 0.6):
            fresh_set[key[:8]] = g.assign(REVENUE=revenue)
    return fresh_set if fresh else chosen


def make_client(brand, g, run):
    client = f"{brand}_{run}"
    root = paths.CLIENTS_DIR / client
    root.mkdir(parents=True, exist_ok=True)
    settings = {"profile": "ecommerce", "target": "revenue"}
    if run == "earlier":
        settings["end_date"] = str((g["DATE_DAY"].max() - pd.Timedelta(weeks=26)).date())
    (root / "settings.json").write_text(json.dumps(settings))

    ads = []
    for source, (platform, campaign) in CHANNELS.items():
        if g[f"{source}_SPEND"].fillna(0).sum() > 0:
            ads.append(pd.DataFrame({"date": g["DATE_DAY"], "platform": platform, "campaign": campaign,
                                     "spend": g[f"{source}_SPEND"].fillna(0), "impressions": g[f"{source}_IMPRESSIONS"],
                                     "clicks": g[f"{source}_CLICKS"], "conversions": np.nan, "conv_value": np.nan}))
    save_table(pd.concat(ads), client, "ads_daily")
    save_table(pd.DataFrame({"date": g["DATE_DAY"], "platform": "shop", "sessions": np.nan, "users": np.nan,
                             "transactions": g["ALL_PURCHASES"], "revenue": g["REVENUE"]}), client, "site_daily")
    if run != "nopromo":
        rate = (g["ALL_PURCHASES_GROSS_DISCOUNT"] / g["ALL_PURCHASES_ORIGINAL_PRICE"]).fillna(0).clip(0, 1) * 100
        save_table(pd.DataFrame({"date": g["DATE_DAY"], "event_type": "promotion", "name": "average discount", "value": rate}),
                   client, "marketing_events")
    (root / "ready.txt").write_text("ok")
    return client


def run_safely(client, models):
    """Run each model; a crash is recorded as a finding instead of stopping the whole test."""
    log = paths.CLIENTS_DIR / client / "status.json"
    if log.exists():                                        # try crashed runs again (after a fix)
        done = json.loads(log.read_text())
        log.write_text(json.dumps({m: s for m, s in done.items() if not str(s["fails"]).startswith("['CRASH")}, indent=2))
    for name in models:
        try:
            run_models(client, [name])
        except Exception as problem:
            status = json.loads(log.read_text()) if log.exists() else {}
            status[name] = {"fails": [f"CRASH {type(problem).__name__}: {str(problem)[:200]}"]}
            log.write_text(json.dumps(status, indent=2))
            print(f"  {client:18s} {name:22s} {status[name]['fails'][0]}", flush=True)


def simple_guess_error(client):
    """Error on the hidden full weeks of a forecast that just repeats the average of the 13 weeks before."""
    from src.measurement.prepare import build_inputs, to_weekly
    y = to_weekly(build_inputs(client))["y"]
    hidden, before = y.iloc[-12:], y.iloc[-26:-13]
    return float((abs(before.mean() - hidden) / hidden).mean())


def score():
    from src.measurement.compare import weekly_holdout
    rows = []
    for log in sorted(paths.CLIENTS_DIR.glob("*/status.json")):
        client, status = log.parent.name, json.loads(log.read_text())
        brand, run = client.rsplit("_", 1)
        ok = [m for m in status if not any(f.startswith("CRASH") for f in status[m]["fails"])]
        hidden = weekly_holdout(client, "revenue", ok).set_index("model")["holdout_weekly_mape"] if ok else {}
        guess = simple_guess_error(client)
        results = load_table(client, "model_results") if (log.parent / "results" / "model_results.csv").exists() else pd.DataFrame()
        for model, s in status.items():
            base = {"brand": brand, "run": run, "model": model, "fails": "; ".join(s["fails"])[:200],
                    "hidden_error": hidden.get(model, np.nan), "simple_guess_error": guess}
            r = results[results["model"] == model] if len(results) else results
            if r.empty:
                rows.append({**base, "campaign": ""})
            for _, c in r.iterrows():
                rows.append({**base, "campaign": c["campaign"], "share": c["spend"] / r["spend"].sum(),
                             **{k: c[k] for k in ["roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]}})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    fresh = "--fresh" in sys.argv
    paths.CLIENTS_DIR = ROOT / ("clients_fresh" if fresh else "clients")
    paths.CLIENTS_DIR.mkdir(parents=True, exist_ok=True)
    if fresh:
        RUNS, SUMMARY = FRESH_RUNS, FRESH_SUMMARY
    if "--score" not in sys.argv:
        brands = chosen_brands(fresh)
        limit = int(sys.argv[sys.argv.index("--brands") + 1]) if "--brands" in sys.argv else len(brands)
        print(f"{len(brands)} brands meet the rule; running {min(limit, len(brands))}", flush=True)
        for brand, g in list(brands.items())[:limit]:
            for run, models in RUNS.items():
                client = f"{brand}_{run}"
                if not (paths.CLIENTS_DIR / client / "ready.txt").exists():
                    make_client(brand, g, run)
                run_safely(client, models)
    scores = score()
    scores.round(4).to_csv(SUMMARY, index=False)
    print("Saved:", paths.show_path(SUMMARY), len(scores), "rows")
