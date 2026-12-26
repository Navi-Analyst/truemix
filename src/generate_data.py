"""
generate_data.py
----------------
Creates 2 years of realistic, synthetic daily marketing data for an
e-commerce business, saved as CSV files in the client's data/ folder.

Each ad platform file uses that platform's OWN column names (just like a
real export), so our pipeline will later have to map them to a standard
format. A few data problems are planted on purpose so our data-quality
checks have something to catch.

Realism (patterns seen in real e-commerce MMM data, e.g. the public Conjura
dataset of ~100 brands; Anderson 2024, CC BY 4.0):
  - Budgets move TOGETHER: a shared monthly budget level, season, growth and
    promotion pushes. Only part of each campaign's variation is its own.
  - Each campaign has its OWN diminishing-returns curve (Hill shape and
    half-point), so no single "default" curve is secretly the truth.
  - Promotions (discount events) lift sales a lot, and marketers spend more
    during them. A model that ignores promotions credits the ads.
  - The business grows (~35% over 2 years) and ad budgets grow with it.
  - Pauses: TikTok goes dark for 3 weeks; YouTube runs in flights.
  - Only some campaigns had a budget test; 4% daily revenue noise.
  - Two lift tests (conversion-lift studies) were run, on the campaigns daily data
    can't pin down: lift_tests_export.csv.

The "true" effect of each channel is saved to data/_truth/truth.json.
Later we can check whether our MMM recovers these true numbers.

Run from the project folder:
    python src/generate_data.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------
# 1. Settings
# ---------------------------------------------------------------
SEED = 42                      # same seed = same data every run
START = "2024-11-25"
END = "2026-11-24"             # about 2 years of daily data
DAILY_NOISE = 0.04             # 4% random day-to-day revenue noise
BUSINESS_GROWTH = 0.35         # organic sales grow 35% over the 2 years
BUDGET_GROWTH = 0.30           # ad budgets grow 30% over the 2 years
PROMO_LIFT = 4.0               # a 25%-off sale lifts organic sales by 4 x 25% = 100% (doubles them)
PROMO_SPEND_PUSH = 1.3         # marketers spend 30% more during a sale
AOV = 85.0                     # average order value
MROI_RECENT_DAYS = 90          # "current" spend = average of the last 90 days (same as the models)
MROI_STEP = 0.10               # marginal ROI = return on the next 10% of spend

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "clients" / "demo_ecommerce" / "data"
TRUTH_DIR = DATA_DIR / "_truth"

rng = np.random.default_rng(SEED)
dates = pd.date_range(START, END, freq="D")
n = len(dates)

# Campaigns: platform, campaign name, average daily spend, true ROI,
# adstock decay (how long the effect lingers), Hill curve shape and half-point
# (as a multiple of the campaign's average adstocked spend; below 1 = saturates
# early, above 1 = room to grow), cost per 1000 impressions, click-through rate,
# and whether it had a 3-week budget test.
CAMPAIGNS = [
    # platform     campaign              spend  roi  decay shape half  cpm   ctr    test
    ("google_ads", "Search_Brand",         400, 3.0, 0.10, 0.9, 0.7, 25.0, 0.080, False),
    ("google_ads", "Search_NonBrand",      900, 2.2, 0.20, 1.2, 1.3, 30.0, 0.040, True),
    ("google_ads", "PMax_Shopping",        700, 2.0, 0.30, 1.0, 1.0, 12.0, 0.015, True),
    ("google_ads", "YouTube_Awareness",    500, 1.2, 0.60, 2.2, 1.4,  8.0, 0.004, False),
    ("meta_ads",   "Prospecting_Broad",   1100, 1.6, 0.50, 1.5, 1.6, 10.0, 0.010, True),
    ("meta_ads",   "Retargeting_DPA",      450, 2.5, 0.20, 0.8, 0.6, 14.0, 0.020, False),
    ("tiktok_ads", "Awareness_Spark",      400, 1.0, 0.55, 1.8, 1.2,  6.0, 0.006, True),
]

# ---------------------------------------------------------------
# 2. Helper functions
# ---------------------------------------------------------------
day_of_year = dates.day_of_year.values
weekday = dates.day_of_week.values  # 0 = Monday


def seasonality():
    """Yearly cycle + weekend bump + holiday spikes (Black Friday, Christmas)."""
    yearly = 1 + 0.15 * np.sin(2 * np.pi * (day_of_year - 80) / 365)
    weekly = np.where(weekday >= 5, 1.08, 1.0)
    holiday = np.ones(n)
    for i, d in enumerate(dates):
        if d.month == 11 and 22 <= d.day <= 30:     # Black Friday / Cyber week
            holiday[i] = 1.6
        elif d.month == 12 and 1 <= d.day <= 23:     # Christmas shopping
            holiday[i] = 1.3
    return yearly * weekly * holiday


def promotions():
    """Sale events: Black Friday week every year at 25% off, plus 4-7 day sales
    every 5-9 weeks at 10-25% off. Returns the daily discount (0 = no sale)."""
    discount = np.zeros(n)
    for year in (2024, 2025, 2026):
        discount[(dates >= f"{year}-11-24") & (dates <= f"{year}-11-30")] = 0.25
    day = 21
    while day < n - 10:
        length = int(rng.integers(4, 8))
        if not discount[day:day + length].any():
            discount[day:day + length] = round(float(rng.uniform(0.10, 0.25)), 2)
        day += int(rng.integers(35, 64))
    return discount


def adstock(x, decay):
    """Ads keep working for a few days after they run (carry-over effect)."""
    out = np.zeros_like(x, dtype=float)
    for t in range(len(x)):
        out[t] = x[t] + (out[t - 1] * decay if t > 0 else 0)
    return out


def hill(x, half, shape):
    """Diminishing returns: each extra dollar does a little less.
    shape > 1 gives an S-curve (needs some spend before it works)."""
    return x ** shape / (x ** shape + half ** shape)


season = seasonality()
discount = promotions()
growth = np.linspace(0, 1, n)

# Shared budget plan: every campaign follows the same monthly budget level
# (finance sets one marketing budget), season, growth and promotion pushes.
month_index = (dates.year - dates.year[0]) * 12 + dates.month - dates.month[0]
monthly_level = np.clip(1 + np.cumsum(rng.normal(0, 0.06, month_index.max() + 1)), 0.75, 1.3)[month_index]
shared_plan = (season * monthly_level * (1 + BUDGET_GROWTH * growth)
               * np.where(discount > 0, PROMO_SPEND_PUSH, 1.0))

# ---------------------------------------------------------------
# 3. Generate spend and results for each campaign
# ---------------------------------------------------------------
rows = {"google_ads": [], "meta_ads": [], "tiktok_ads": []}
spend_by_campaign = {}
true_rev_by_campaign = {}
media_revenue = np.zeros(n)
truth = {"description": "True parameters used to create the data", "campaigns": []}

for platform, campaign, avg_spend, roi, decay, shape, half_x, cpm, ctr, has_test in CAMPAIGNS:
    # This campaign's own variation on top of the shared plan: weekly budget
    # tweaks and daily delivery noise.
    own_weekly = np.repeat(rng.uniform(0.75, 1.25, n // 7 + 1), 7)[:n]
    daily = np.clip(rng.normal(1.0, 0.15, n), 0.5, 1.5)
    spend = avg_spend * shared_plan * own_weekly * daily

    if has_test:                                   # one 3-week test: budget x1.5 or x0.5
        first = int(rng.choice(np.arange(60, n - 120, 7)))
        spend[first:first + 21] *= rng.choice([1.5, 0.5])
    if campaign == "Awareness_Spark":              # paused for 3 weeks (creative refresh)
        spend[(dates >= "2025-08-04") & (dates <= "2025-08-24")] = 0
    if campaign == "YouTube_Awareness":            # runs in flights: 2 weeks off, twice
        spend[(dates >= "2025-04-07") & (dates <= "2025-04-20")] = 0
        spend[(dates >= "2026-02-02") & (dates <= "2026-02-15")] = 0
    if campaign == "Retargeting_DPA":              # a REAL Black Friday push the checks will flag
        spend[dates == "2025-11-28"] *= 6

    spend = np.round(spend, 2)
    spend_by_campaign[campaign] = spend
    impressions = np.round(spend / cpm * 1000 * rng.normal(1, 0.08, n)).astype(int)
    clicks = np.round(impressions * ctr * rng.normal(1, 0.10, n)).astype(int)

    # True revenue this campaign drives (carry-over + its own diminishing-returns curve)
    stocked = adstock(spend, decay)
    effect = hill(stocked, half_x * stocked.mean(), shape)
    scale = roi * spend.sum() / effect.sum()      # makes total ROI = roi
    true_rev = effect * scale
    true_rev_by_campaign[campaign] = true_rev
    media_revenue += true_rev

    # What the platform *reports* (platforms over-credit themselves)
    over_credit = {"google_ads": 1.3, "meta_ads": 1.6, "tiktok_ads": 1.8}[platform]
    reported_value = true_rev * over_credit * rng.normal(1, 0.15, n)
    reported_conv = np.round(reported_value / AOV, 1)

    # True MARGINAL ROI: extra revenue per extra $1 if this campaign spent 10% more,
    # every day, than its average over the last 90 days (steady state: daily spend s
    # builds up to s / (1 - decay)). This is what budget decisions need.
    level = spend[-MROI_RECENT_DAYS:].mean()
    steady = lambda s: scale * hill(s / (1 - decay), half_x * stocked.mean(), shape)
    true_mroi = (steady(level * (1 + MROI_STEP)) - steady(level)) / (level * MROI_STEP)

    truth["campaigns"].append({
        "platform": platform, "campaign": campaign,
        "true_roi": roi, "true_mroi": round(float(true_mroi), 3),
        "mroi_spend_level": round(float(level), 2),
        "adstock_decay": decay,
        "hill_shape": shape, "half_saturation_x_avg": half_x,
        "had_budget_test": has_test,
        "total_spend": round(float(spend.sum()), 2),
        "true_revenue": round(float(true_rev.sum()), 2),
    })

    for i, d in enumerate(dates):
        rows[platform].append({
            "date": d, "campaign": campaign, "spend": spend[i],
            "impressions": impressions[i], "clicks": clicks[i],
            "conversions": reported_conv[i],
            "conv_value": round(float(reported_value[i]), 2),
        })

# ---------------------------------------------------------------
# 4. GA4 site data (the "truth" of total sales) and the promotions calendar
# ---------------------------------------------------------------
baseline = 9000 * season * (1 + BUSINESS_GROWTH * growth)    # organic sales, growing
promo_effect = baseline * PROMO_LIFT * discount               # extra sales from discounts
noise = rng.normal(1, DAILY_NOISE, n)
total_revenue = (baseline + promo_effect + media_revenue) * noise
transactions = np.round(total_revenue / AOV).astype(int)
sessions = np.round(transactions / 0.025 * rng.normal(1, 0.05, n)).astype(int)
users = np.round(sessions * 0.78).astype(int)

ga4 = pd.DataFrame({
    "date": dates.strftime("%Y%m%d"),          # GA4 exports dates as 20241125
    "sessions": sessions,
    "totalUsers": users,
    "transactions": transactions,
    "purchaseRevenue": np.round(total_revenue, 2),
})

# Promotions calendar, one row per sale day (like a store's discount schedule)
on_sale = discount > 0
promos = pd.DataFrame({
    "Date": dates[on_sale].strftime("%Y-%m-%d"),
    "Promotion": ["Black Friday sale" if (d.month == 11 and d.day >= 24) else "Site-wide sale"
                  for d in dates[on_sale]],
    "Discount %": np.round(discount[on_sale] * 100).astype(int),
})

corr = np.corrcoef(np.array(list(spend_by_campaign.values())))
# Lift tests (conversion-lift studies): for 4 weeks the platform holds back 10% of the
# audience and measures the extra revenue the campaign caused, scaled to the whole campaign,
# with a 12% margin of error. Aimed at the campaigns the models get most wrong. A separate
# random stream keeps every other file identical.
LIFT_TESTS = [  # test id, platform, campaign, start, end, test type as the client logged it
    ("LT-001", "google_ads", "Search_Brand", "2026-03-02", "2026-03-29", "Holdout"),
    ("LT-002", "meta_ads", "Retargeting_DPA", "2026-05-04", "2026-05-31", ""),   # left blank on purpose:
]                                                                               # TrueMix suggests, you confirm
LIFT_ERROR = 0.12
lift_rng = np.random.default_rng(SEED + 1)
lift_rows, truth["lift_tests"] = [], []
for test_id, platform, campaign, start, end, test_type in LIFT_TESTS:
    window = (dates >= start) & (dates <= end)
    true_extra = float(true_rev_by_campaign[campaign][window].sum())
    measured = true_extra * lift_rng.normal(1, LIFT_ERROR)
    test_spend = float(spend_by_campaign[campaign][window].sum())
    lift_rows.append({"Study ID": test_id, "Platform": platform, "Campaign": campaign,
                      "Start date": start, "End date": end, "KPI": "revenue", "Test type": test_type,
                      "Spend during study": round(test_spend, 2),
                      "Spend change": round(-test_spend, 2) if test_type else None,
                      "Incremental value": round(measured, 2),
                      "Std. error": round(LIFT_ERROR * true_extra, 2),
                      "Method": "conversion lift (10% audience holdout)"})
    truth["lift_tests"].append({"test_id": test_id, "campaign": campaign,
                                "true_incremental": round(true_extra, 2),
                                "true_roi_in_test": round(true_extra / test_spend, 3),
                                "measured_roi_in_test": round(measured / test_spend, 3)})
lift_tests = pd.DataFrame(lift_rows)

truth["baseline_revenue"] = round(float((baseline * noise).sum()), 2)
truth["promotion_revenue"] = round(float((promo_effect * noise).sum()), 2)
truth["media_revenue"] = round(float((media_revenue * noise).sum()), 2)
truth["promotion_lift_per_discount_point"] = PROMO_LIFT
truth["average_spend_correlation"] = round(float(corr[np.triu_indices(len(CAMPAIGNS), 1)].mean()), 2)

# ---------------------------------------------------------------
# 5. Rename columns to each platform's REAL export format
# ---------------------------------------------------------------
google = pd.DataFrame(rows["google_ads"])
google["date"] = google["date"].dt.strftime("%Y-%m-%d")
google = google.rename(columns={
    "date": "Day", "campaign": "Campaign", "spend": "Cost",
    "impressions": "Impr.", "clicks": "Clicks",
    "conversions": "Conversions", "conv_value": "Conv. value",
})

meta = pd.DataFrame(rows["meta_ads"])
meta["date"] = meta["date"].dt.strftime("%m/%d/%Y")        # US date format
meta = meta.rename(columns={
    "date": "Reporting starts", "campaign": "Campaign name",
    "spend": "Amount spent (USD)", "impressions": "Impressions",
    "clicks": "Link clicks", "conversions": "Purchases",
    "conv_value": "Purchases conversion value",
})

tiktok = pd.DataFrame(rows["tiktok_ads"])
tiktok["date"] = tiktok["date"].dt.strftime("%Y-%m-%d")
tiktok = tiktok.rename(columns={
    "date": "Date", "campaign": "Campaign name", "spend": "Cost",
    "impressions": "Impressions", "clicks": "Clicks",
    "conversions": "Conversions", "conv_value": "Total purchase value",
})

# ---------------------------------------------------------------
# 6. Plant data problems on purpose (our checks should catch these)
# ---------------------------------------------------------------
planted = []

# a) Duplicate rows in Meta (export downloaded twice for a few days)
dupes = meta.iloc[100:103]
meta = pd.concat([meta, dupes], ignore_index=True)
planted.append("meta_ads: 3 duplicate rows")

# b) Missing week in TikTok (tracking outage)
tiktok = tiktok[~tiktok["Date"].between("2025-06-10", "2025-06-16")]
planted.append("tiktok_ads: missing 2025-06-10 to 2025-06-16")

# c) Negative cost in Google Ads (refund recorded wrong)
google.loc[250, "Cost"] = -abs(google.loc[250, "Cost"])
planted.append(f"google_ads: negative Cost on {google.loc[250, 'Day']}")

# d) More clicks than impressions (bad data)
google.loc[400, "Clicks"] = google.loc[400, "Impr."] + 500
planted.append(f"google_ads: Clicks > Impr. on {google.loc[400, 'Day']}")

# e) Extreme spend spike in Meta (typo: extra zero)
meta.loc[300, "Amount spent (USD)"] = meta.loc[300, "Amount spent (USD)"] * 10
planted.append(f"meta_ads: 10x spend spike on {meta.loc[300, 'Reporting starts']}")

truth["planted_issues"] = planted
truth["real_spike_to_keep"] = "meta_ads Retargeting_DPA 2025-11-28 (Black Friday push, 6x)"

# ---------------------------------------------------------------
# 7. Save everything
# ---------------------------------------------------------------
DATA_DIR.mkdir(parents=True, exist_ok=True)
TRUTH_DIR.mkdir(exist_ok=True)

google.to_csv(DATA_DIR / "google_ads_export.csv", index=False)
meta.to_csv(DATA_DIR / "meta_ads_export.csv", index=False)
tiktok.to_csv(DATA_DIR / "tiktok_ads_export.csv", index=False)
ga4.to_csv(DATA_DIR / "ga4_export.csv", index=False)
promos.to_csv(DATA_DIR / "promotions_export.csv", index=False)
lift_tests.to_csv(DATA_DIR / "lift_tests_export.csv", index=False)
with open(TRUTH_DIR / "truth.json", "w") as f:
    json.dump(truth, f, indent=2)

print("Done! Files created in:", DATA_DIR)
for name, df in [("google_ads_export.csv", google), ("meta_ads_export.csv", meta),
                 ("tiktok_ads_export.csv", tiktok), ("ga4_export.csv", ga4),
                 ("promotions_export.csv", promos), ("lift_tests_export.csv", lift_tests)]:
    print(f"  {name:<25} {len(df):>6,} rows")
print(f"  Total ad spend:  ${sum(c['total_spend'] for c in truth['campaigns']):,.0f}")
print(f"  Total revenue:   ${ga4['purchaseRevenue'].sum():,.0f}")
print(f"  Revenue split:   {truth['baseline_revenue'] / 1e6:.1f}M baseline, "
      f"{truth['promotion_revenue'] / 1e6:.1f}M promotions, {truth['media_revenue'] / 1e6:.1f}M ads")
print(f"  Average correlation between campaign budgets: {truth['average_spend_correlation']}")
print("  Planted issues:", len(planted), "(see data/_truth/truth.json)")
