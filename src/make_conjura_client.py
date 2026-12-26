"""
make_conjura_client.py: turn one real brand from the Conjura dataset into a TrueMix client (a dev tool, not a module).

Source: Anderson (2024), Conjura MMM dataset, figshare DOI 10.6084/m9.figshare.25314841.v3, licence CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). Changes made: one brand's "All Territories" series, its last 730
days, converted into platform-style export files (below); nothing else altered. The brand stays anonymous.

Which brand: chosen by the rule in docs/benchmarks/2026-12-21-conjura-demo-brand-plan.md, written before any model
was run for it (brand cb746966: an auto parts and services shop selling in US dollars, all ad spend on Google).

Files written to clients/real_brand_conjura/data/, then the normal pipeline takes over (checks, fixes, models):
  google_ads_export.csv        Day, Campaign, Cost, Impr., Clicks (one row per campaign per day with activity)
  analytics_sales_export.csv   date, transactions, purchaseRevenue (sales after discounts)
  promotions_export.csv        Date, Promotion, Discount % (the day's average discount, days with a discount only)
Conjura has no platform-reported conversions or site sessions; those columns are optional and left out.

Set-up: conjura_mmm_data.csv in benchmarks/conjura/source/ (kept on this PC only; figshare blocks automatic
downloads). Run from the project folder:  python -m src.make_conjura_client
"""

import json

import pandas as pd

import src.core.paths as paths

SOURCE = paths.PROJECT_ROOT / "benchmarks" / "conjura" / "source" / "conjura_mmm_data.csv"
BRAND = "cb746966"
CLIENT = "real_brand_conjura"
DAYS = 730
CAMPAIGNS = {"GOOGLE_PAID_SEARCH": "Google_Search", "GOOGLE_SHOPPING": "Google_Shopping", "GOOGLE_PMAX": "Google_PMax"}
SETTINGS = {"profile": "ecommerce", "target": "revenue", "display_name": "Real brand (Conjura data)",
            "source": "Anderson (2024), Conjura MMM dataset, figshare DOI 10.6084/m9.figshare.25314841.v3, CC BY 4.0. "
                      "One anonymous brand's last 730 days, converted into platform-style export files."}


def brand_rows():
    data = pd.read_csv(SOURCE, parse_dates=["DATE_DAY"])
    g = data[(data["TERRITORY_NAME"] == "All Territories") & data["MMM_TIMESERIES_ID"].str.startswith(BRAND)]
    if g.empty:
        raise SystemExit(f"Brand {BRAND} not found in {SOURCE}")
    g = g.sort_values("DATE_DAY")
    return g[g["DATE_DAY"] > g["DATE_DAY"].max() - pd.Timedelta(days=DAYS)]


def exports(g):
    ads = []
    for source, campaign in CAMPAIGNS.items():
        spend, impr, clicks = g[f"{source}_SPEND"], g[f"{source}_IMPRESSIONS"], g[f"{source}_CLICKS"]
        active = (spend.fillna(0) > 0) | (impr.fillna(0) > 0)               # an export lists days with activity
        ads.append(pd.DataFrame({"Day": g["DATE_DAY"].dt.strftime("%Y-%m-%d"), "Campaign": campaign,
                                 "Cost": spend.fillna(0).round(2), "Impr.": impr, "Clicks": clicks})[active.to_numpy()])
    google = pd.concat(ads).sort_values(["Day", "Campaign"])
    for col in ("Impr.", "Clicks"):
        google[col] = google[col].astype("Int64")
    revenue = g["ALL_PURCHASES_ORIGINAL_PRICE"] - g["ALL_PURCHASES_GROSS_DISCOUNT"]
    site = pd.DataFrame({"date": g["DATE_DAY"].dt.strftime("%Y%m%d"), "transactions": g["ALL_PURCHASES"].astype("Int64"),
                         "purchaseRevenue": revenue.round(2)})
    discount = (g["ALL_PURCHASES_GROSS_DISCOUNT"] / g["ALL_PURCHASES_ORIGINAL_PRICE"] * 100).fillna(0).clip(0, 100)
    promos = pd.DataFrame({"Date": g["DATE_DAY"].dt.strftime("%Y-%m-%d"), "Promotion": "Average discount",
                           "Discount %": discount.round(2)})[(discount > 0).to_numpy()]
    return {"google_ads_export.csv": google, "analytics_sales_export.csv": site, "promotions_export.csv": promos}


def main():
    root = paths.CLIENTS_DIR / CLIENT
    (root / "data").mkdir(parents=True, exist_ok=True)
    for name, table in exports(brand_rows()).items():
        table.to_csv(root / "data" / name, index=False)
        print(f"  {name}: {len(table):,} rows")
    settings = root / "settings.json"
    current = json.loads(settings.read_text()) if settings.exists() else {}
    settings.write_text(json.dumps({**current, **SETTINGS}, indent=2))
    print(f"Client ready: clients/{CLIENT}. Next: python -m src.data_ops.pipeline {CLIENT}")


if __name__ == "__main__":
    main()
