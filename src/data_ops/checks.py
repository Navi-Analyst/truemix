"""
checks.py: data-quality checks on the standard tables from load_data.py.

Each check looks for one kind of problem and returns a list of issues it found.
run_checks() runs them all and builds a pass / warn / fail report:

  pass : nothing found
  warn : something looks odd but could be real; a human should look
  fail : the data is wrong and would mislead the models if left in

Nothing is fixed here. Fixes come later, with your approval.

Part of the Data Ops module. Reads only the standard ads_daily / site_daily /
marketing_events / lift_tests tables (plus Data Ops' own load report) and produces dq_report / dq_issues.

Run from the project folder:  python -m src.data_ops.checks [client]
"""

import pandas as pd

from src.core.paths import client_from_command_line
from src.core.profiles import all_targets
from src.core.schema import columns
from src.data_ops.load_data import load_client

SPIKE_MULTIPLIER = 5     # flag a day when spend is over 5x the campaign's typical spend
SPIKE_WINDOW_DAYS = 15   # "typical" = median spend over the surrounding 15 days
SPIKE_MIN_SPEND = 100    # ignore jumps on very small amounts


def issue(platform, detail, campaign="", date=None, code="", ref=""):
    """One problem found by a check, in a consistent shape. `code` names the kind of problem and
    `ref` what it's about (e.g. a lift test's ID), so a fix never has to read them from the message."""
    return {"platform": platform, "campaign": campaign, "date": date, "detail": detail, "code": code, "ref": ref}


# ---------------------------------------------------------------
# The individual checks
# ---------------------------------------------------------------

def check_file_structure(load_report):
    """Files that couldn't be read, or columns that went missing, appeared, or held bad dates."""
    found = []
    for _, r in load_report.iterrows():
        if r["status"] != "loaded":
            found.append(issue("?", f"{r['file']}: {r['status']}"))
            continue
        if r["missing_columns"]:
            found.append(issue(r["platform"], f"{r['file']}: expected column(s) missing: {r['missing_columns']}"))
        if r["extra_columns"]:
            found.append(issue(r["platform"], f"{r['file']}: new column(s) not in mapping: {r['extra_columns']}"))
        if r["bad_dates"]:
            found.append(issue(r["platform"], f"{r['file']}: {r['bad_dates']} date(s) could not be read"))
        if r.get("bad_numbers", 0):
            found.append(issue(r["platform"], f"{r['file']}: {r['bad_numbers']} value(s) could not be read as numbers"))
        if isinstance(r.get("blank_numbers"), str) and r["blank_numbers"]:
            found.append(issue(r["platform"], f"{r['file']}: blank value(s) in {r['blank_numbers']}"))
    return found


def check_duplicates(ads):
    """The same platform + campaign + day appearing more than once (within one ad account, when the export
    names accounts: two accounts may run campaigns with the same name)."""
    key = ["date", "platform"] + (["account"] if "account" in ads.columns else []) + ["campaign"]
    extra_copies = ads[ads.duplicated(subset=key, keep="first")]
    found = []
    for _, r in extra_copies.iterrows():
        same_key = ads[(ads[key] == r[key]).all(axis=1)]
        kind = "identical copy" if len(same_key.drop_duplicates()) == 1 else "same day, different numbers"
        found.append(issue(r["platform"], f"duplicate row ({kind})", r["campaign"], r["date"]))
    return found


def find_gaps(dates):
    """Turn a list of dates into missing ranges like (start, end, number_of_days)."""
    dates = pd.Series(sorted(set(dates)))
    full = pd.date_range(dates.min(), dates.max(), freq="D")
    missing = full.difference(dates)
    if missing.empty:
        return []
    # Group consecutive missing days into one range.
    groups = (pd.Series(missing).diff() != pd.Timedelta(days=1)).cumsum()
    return [(g.min(), g.max(), len(g)) for _, g in pd.Series(missing).groupby(groups.values)]


def check_missing_dates(ads, site):
    """Days missing in the middle of a campaign's (or GA4's) date range."""
    found = []
    for (platform, campaign), g in ads.groupby(["platform", "campaign"]):
        for start, end, days in find_gaps(g["date"]):
            found.append(issue(platform, f"no data {start:%Y-%m-%d} to {end:%Y-%m-%d} ({days} days)",
                               campaign, start))
    for platform, g in site.groupby("platform"):
        for start, end, days in find_gaps(g["date"]):
            found.append(issue(platform, f"no data {start:%Y-%m-%d} to {end:%Y-%m-%d} ({days} days)",
                               date=start))
    return found


def check_negative_values(ads, site):
    """Spend, clicks, revenue, etc. can never be below zero."""
    found = []
    for table, cols in [(ads, ["spend", "impressions", "clicks", "conversions", "conv_value"]),
                        (site, ["sessions", "users", "transactions", "revenue"])]:
        for col in cols:
            for _, r in table[table[col] < 0].iterrows():
                found.append(issue(r["platform"], f"{col} is negative ({r[col]:,.2f})",
                                   r.get("campaign", ""), r["date"]))
    return found


def check_clicks_vs_impressions(ads):
    """You can't get more clicks than times the ad was shown."""
    bad = ads[ads["clicks"] > ads["impressions"]]
    return [issue(r["platform"], f"clicks ({r['clicks']:,}) > impressions ({r['impressions']:,})",
                  r["campaign"], r["date"]) for _, r in bad.iterrows()]


def check_spend_spikes(ads):
    """A day's spend far above that campaign's typical spend around that time (e.g. an extra zero)."""
    df = ads.drop_duplicates(subset=["date", "platform", "campaign"]).sort_values("date")
    found = []
    for (platform, campaign), g in df.groupby(["platform", "campaign"]):
        typical = g["spend"].rolling(SPIKE_WINDOW_DAYS, center=True, min_periods=5).median()
        spikes = g[(g["spend"] > SPIKE_MULTIPLIER * typical) & (g["spend"] > SPIKE_MIN_SPEND)]
        for idx, r in spikes.iterrows():
            ratio = r["spend"] / typical[idx]
            found.append(issue(platform, f"spend ${r['spend']:,.0f} is {ratio:.1f}x the typical "
                                         f"${typical[idx]:,.0f}", campaign, r["date"]))
    return found


def check_events(events, ads, site):
    """Promotions and other events: one row per event per day, sensible values, inside the data's dates."""
    if events is None or events.empty:
        return []
    found = []
    for _, r in events[events.duplicated(subset=["date", "event_type", "name"], keep="first")].iterrows():
        found.append(issue("events", f"{r['event_type']} '{r['name']}' listed twice", date=r["date"]))
    promos = events[events["event_type"] == "promotion"]
    for _, r in promos[(promos["value"] < 0) | (promos["value"] > 100)].iterrows():
        found.append(issue("events", f"discount {r['value']}% is outside 0-100%", date=r["date"]))
    start = max(ads["date"].min(), site["date"].min())
    end = min(ads["date"].max(), site["date"].max())
    outside = events[(events["date"] < start) | (events["date"] > end)]
    if len(outside):
        found.append(issue("events",
                           f"{len(outside)} event day(s) fall outside the ads/site dates ({start:%Y-%m-%d} to {end:%Y-%m-%d})"))
    return found


TEST_TYPES = {"holdout", "budget_change"}


def check_lift_tests(tests, ads):
    """Experiments must name a campaign we have, have readable dates in order inside the ads data,
    a positive spend and standard error (the error says how precise the test was), a known test
    type (a budget-change test also needs its spend change) and a target the profiles know."""
    if tests is None or tests.empty:
        return []
    found = []
    known = set(zip(ads["platform"], ads["campaign"]))
    targets = all_targets()
    first, last = ads["date"].min(), ads["date"].max()
    for _, r in tests.iterrows():
        problems = []
        if (r["platform"], r["campaign"]) not in known:
            problems.append(f"campaign '{r['campaign']}' is not in the ads data")
        if pd.isna(r["start_date"]) or pd.isna(r["end_date"]) or r["end_date"] < r["start_date"]:
            problems.append("start/end dates are missing or in the wrong order")
        elif r["start_date"] < first or r["end_date"] > last:
            problems.append("test dates fall outside the ads data")
        if not r["spend_in_test"] > 0:
            problems.append("spend during the test must be above 0")
        if not r["standard_error"] > 0:
            problems.append("standard error must be above 0")
        if r.get("target") not in targets:
            problems.append(f"target '{r.get('target')}' isn't one TrueMix knows ({', '.join(targets)})")
        test_type = r.get("test_type")
        if pd.isna(test_type) or test_type == "":
            found.append(issue("lift_tests", f"test '{r['test_id']}': test type not given (holdout or budget change)",
                               r["campaign"], r["start_date"], code="lift_test_type_missing", ref=r["test_id"]))
        elif test_type not in TEST_TYPES:
            problems.append(f"test type '{test_type}' should be 'holdout' or 'budget change'")
        elif test_type == "budget_change" and pd.isna(r.get("spend_change")):
            problems.append("a budget-change test needs its spend change (e.g. +5000)")
        for p in problems:
            found.append(issue("lift_tests", f"test '{r['test_id']}': {p}", r["campaign"], r["start_date"],
                               ref=r["test_id"]))
    return found


def check_currency_and_units(load_report):
    """Amounts that couldn't be converted into the reporting currency (a missing exchange rate, an unreadable
    currency code), and money columns that look like micros without a rule to divide them (units.py)."""
    found = []
    for _, r in load_report.iterrows():
        if r.get("status") != "loaded":
            continue
        for text in str(r.get("currency_problems") or "").split(" | "):
            if text and text != "nan":
                found.append(issue(r["platform"], f"{r['file']}: {text}", code="currency"))
        for text in str(r.get("unit_warnings") or "").split("; "):
            if text and text != "nan":
                found.append(issue(r["platform"], f"{r['file']}: {text}", code="units"))
    return found


# ---------------------------------------------------------------
# Run everything and build the report
# ---------------------------------------------------------------

# (name, status if anything is found, plain-English meaning, how to run it on the tables)
CHECKS = [
    ("File structure",       "fail", "Files and columns match the mapping",
        lambda t, rep: check_file_structure(rep)),
    ("Currency and units",   "fail", "Every amount is in the reporting currency, in whole units (not micros)",
        lambda t, rep: check_currency_and_units(rep)),
    ("Duplicate rows",       "fail", "Each campaign appears once per day",
        lambda t, rep: check_duplicates(t["ads_daily"])),
    ("Missing dates",        "warn", "No gaps in the middle of the data",
        lambda t, rep: check_missing_dates(t["ads_daily"], t["site_daily"])),
    ("Negative values",      "fail", "Spend, clicks, revenue etc. are never below 0",
        lambda t, rep: check_negative_values(t["ads_daily"], t["site_daily"])),
    ("Clicks > impressions", "fail", "Clicks never exceed impressions",
        lambda t, rep: check_clicks_vs_impressions(t["ads_daily"])),
    ("Spend spikes",         "warn", f"No day over {SPIKE_MULTIPLIER}x typical spend",
        lambda t, rep: check_spend_spikes(t["ads_daily"])),
    ("Events",               "warn", "Promotions etc.: no repeats, sensible values, inside the data's dates",
        lambda t, rep: check_events(t.get("marketing_events"), t["ads_daily"], t["site_daily"])),
    ("Lift tests",           "warn", "Experiments: known campaign and target, valid dates, spend and error above 0, test type given",
        lambda t, rep: check_lift_tests(t.get("lift_tests"), t["ads_daily"])),
]


# Problems no decision can settle: the data must be corrected (e.g. exchange rates added). They are never offered
# "keep as is", and the clean data isn't published while any is left (pipeline.publish).
BLOCKING = {"Currency and units"}

REQUIRED = [("ads_daily", "No ad-platform file was recognised in the data folder (Google, Meta, TikTok...)"),
            ("site_daily", "No site file (e.g. GA4) was found, so the target (revenue/orders) can't be built")]


def run_checks(tables, load_report):
    """Run every check on the standard tables (a dict like load_data returns).
    Returns (summary, issues): one row per check, one row per problem.
    Optional tables (promotions, lift tests) that are missing or empty simply pass.
    If the ad or site data is missing altogether, the other checks can't run: one plain
    "Required files" failure says what's missing instead."""
    summary_rows, issue_rows = [], []

    missing = [text for name, text in REQUIRED
               if tables.get(name) is None or tables[name].dropna(subset=["date"]).empty]
    checks = CHECKS
    if missing:
        summary_rows.append({"check": "Required files", "status": "fail", "issues": len(missing),
                             "what_it_checks": "At least one ad-platform file and one site file are present"})
        issue_rows += [{"check": "Required files", "status": "fail", **issue("?", text)} for text in missing]
        checks = CHECKS[:2]                 # still the file-level checks: unrecognised files usually explain why

    for name, severity, meaning, run in checks:
        found = run(tables, load_report)
        summary_rows.append({"check": name, "status": severity if found else "pass",
                             "issues": len(found), "what_it_checks": meaning})
        issue_rows += [{"check": name, "status": severity, **f} for f in found]

    summary = pd.DataFrame(summary_rows)
    issues = pd.DataFrame(issue_rows, columns=columns("dq_issues") + ["code", "ref"])
    return summary, issues


def overall_status(summary):
    """The worst status across all checks."""
    for level in ["fail", "warn"]:
        if (summary["status"] == level).any():
            return level
    return "pass"


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 80)

    client = client_from_command_line()
    tables, load_report = load_client(client)
    summary, issues = run_checks(tables, load_report)

    print(f"\n=== Data-quality report: {client} (raw data, before fixes) ===")
    print(summary.to_string(index=False))
    print(f"\nOverall: {overall_status(summary).upper()}")

    print(f"\n=== Issues found ({len(issues)}) ===")
    issues["date"] = pd.to_datetime(issues["date"]).dt.strftime("%Y-%m-%d").fillna("")
    print(issues.to_string(index=False))
