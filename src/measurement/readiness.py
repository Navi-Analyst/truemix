"""
readiness.py: is the data fit to model? A gate every model passes before it fits (data reliability, phase 3).

The checks run on the clean tables the models would receive (ads_daily, site_daily; plus Data Ops' dq_report for
amounts that couldn't be converted). Each check has a name, a severity, the rows that failed (a few shown) and how
to fix it.

FAIL (no model runs: its answers would be wrong, not just uncertain)
  - Sales days missing            target days missing or blank inside the modelling window
  - Weeks with no ad data         a whole week with no row from ANY ad platform while sales continue (a lost export)
  - Spend at zero while ads ran   a campaign at $0 for 7+ days in a row while it still had impressions or clicks
  - Sales at zero, visits continue  the target at 0 for 3+ days in a row while sessions or users continue (tracking)
  - Amounts not converted         an export's amounts couldn't be put into the reporting currency (Data Ops)
  - Duplicate rows                the same day and campaign twice (it would be counted twice)
WARN (the models run; their answers deserve more caution)
  - Short history                 under 52 weeks in the window
  - Spend barely varies           a main campaign's weekly spend hardly moves (the models can't see its effect)
  - Channels move together        two main campaigns' weekly spend moves in lockstep (they can't be told apart)
  - Sales look like platform conversions   the "site" target matches what the ad platforms claim, day after day
The WARN limits are the trust check's own (trust.LIMITS), so the two never disagree.

Also used before anything is published: the Run page runs `assess` on freshly uploaded data (with its fixes), so
problems surface at upload, not after a 2-minute model run.

Writes the contract table `readiness` (results/). Run: python -m src.measurement.readiness [client] [target]
"""

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line
from src.core.profiles import choose_target, modelling_window
from src.core.tables import load_table, save_rows

SPEND_ZERO_RUN = 7          # days in a row at $0 spend with impressions or clicks still coming in
SALES_ZERO_RUN = 3          # days in a row with the target at 0 while visits continue
MAIN_SHARE = 0.03           # "main" campaign: over 3% of spend (trust.LIMITS["size"])
LOOKS_LIKE_PLATFORM = 0.02  # the site target within 2% of the platforms' claim...
ON_MOST_DAYS = 0.8          # ...on 80% of days or more
SHOW = 5                    # failing rows shown per check


def _day(d):
    """One date style on every screen (marketing review 2026-12-23 #9): 18 Aug 2025."""
    d = pd.Timestamp(d)
    return f"{d.day} {d:%b %Y}"


def _runs(flag):
    """Runs of consecutive True days: list of (first day, last day, length)."""
    flag = flag.astype(bool)
    if not flag.any():
        return []
    group = (flag != flag.shift()).cumsum()
    return [(g.index.min(), g.index.max(), len(g)) for _, g in flag.groupby(group) if g.iloc[0]]


def _span(a, b, n=None):
    return f"{pd.Timestamp(a):%Y-%m-%d} to {pd.Timestamp(b):%Y-%m-%d}" + (f" ({n} days)" if n else "")


def _result(check, severity, failing, fix, what):
    """One row of the readiness table. failing: list of short texts (one per failing row)."""
    return {"check": check, "severity": severity, "status": severity if failing else "pass",
            "rows": len(failing), "example": "; ".join(failing[:SHOW]) + (" ..." if len(failing) > SHOW else ""),
            "fix": fix if failing else "", "what_it_checks": what}


def window(ads, site, chosen=(None, None), incomplete=None):
    """The days covered by both ad and site data, inside the window chosen in settings.json (prepare uses it too),
    ending before any unfinished recent day (data_ops/recent.py; `incomplete` = None when they are to be used)."""
    start = max(ads["date"].min(), site["date"].min())
    end = min(ads["date"].max(), site["date"].max())
    first, last = chosen
    if incomplete is not None and len(incomplete):
        end = min(end, pd.to_datetime(incomplete["date"]).min() - pd.Timedelta(days=1))
    return max(start, first or start), min(end, last or end)


def left_out(client):
    """The unfinished recent days the models leave out: (table, used_anyway). The table is empty when there are none."""
    from src.core.profiles import client_settings
    try:
        table = load_table(client, "incomplete_days")
    except FileNotFoundError:
        table = pd.DataFrame(columns=["date", "platform", "reason"])
    return table, bool(client_settings(client).get("use_incomplete_days"))


def assess(ads, site, target_column, chosen=(None, None), dq_report=None, result_name="sales", incomplete=None,
           use_incomplete=False, promotion_questions=None):
    """Every readiness check on the given tables. Returns a DataFrame (one row per check).
    incomplete: the unfinished recent days (data_ops/recent.py); left out of the window unless use_incomplete."""
    from src.measurement.trust import LIMITS        # same module (Measurement): one set of limits
    ads, site = ads.copy(), site.copy()
    ads["date"], site["date"] = pd.to_datetime(ads["date"]), pd.to_datetime(site["date"])
    start, end = window(ads, site, chosen, None if use_incomplete else incomplete)
    days = pd.date_range(start, end, freq="D")
    ads = ads[(ads["date"] >= start) & (ads["date"] <= end)]
    site = site[(site["date"] >= start) & (site["date"] <= end)]
    out = []

    # --- FAIL ------------------------------------------------------------------------------------
    y = site.groupby("date")[target_column].sum(min_count=1).reindex(days)
    out.append(_result("Sales days missing", "fail", [_span(a, b, n) for a, b, n in _runs(y.isna())],
                       "Add the missing days to the site export (e.g. GA4) and upload it again.",
                       f"Every day in the window has {result_name}"))

    weeks = pd.Series(days, index=days).dt.to_period("W-SUN")
    full_weeks = weeks.value_counts()[lambda c: c == 7].index
    ad_days = set(ads["date"].dropna())
    empty = [w for w in sorted(full_weeks) if not any(d in ad_days for d in pd.date_range(w.start_time, periods=7))]
    out.append(_result("Weeks with no ad data", "fail", [f"week of {_day(w.start_time)}" for w in empty],
                       "No ad platform has any row in these weeks while sales continue: an export is probably "
                       "missing a stretch. Re-export that period from each platform.",
                       "Every week has data from at least one ad platform"))

    broken = []
    for camp, g in ads.groupby("campaign"):
        day = g.groupby("date")[["spend", "impressions", "clicks"]].sum(min_count=1)
        delivered = (day["impressions"].fillna(0) > 0) | (day["clicks"].fillna(0) > 0)
        flag = ((day["spend"].fillna(0) <= 0) & delivered).reindex(pd.date_range(day.index.min(), day.index.max()),
                                                                    fill_value=False)
        broken += [f"{camp}: {_span(a, b, n)}" for a, b, n in _runs(flag) if n >= SPEND_ZERO_RUN]
    out.append(_result("Spend at zero while ads ran", "fail", broken,
                       "The campaign kept getting impressions or clicks but its cost is $0: usually a broken cost "
                       "column in the export. Re-export it from the platform.",
                       f"No campaign shows $0 spend for {SPEND_ZERO_RUN}+ days while still delivering"))

    visits = [c for c in ("sessions", "users") if c in site.columns and site[c].notna().any()]
    lost = []
    if visits:
        day = site.groupby("date")[[target_column, *visits]].sum(min_count=1).reindex(days)
        flag = (day[target_column].fillna(np.nan) <= 0) & (day[visits].fillna(0) > 0).any(axis=1)
        lost = [_span(a, b, n) for a, b, n in _runs(flag) if n >= SALES_ZERO_RUN]
    out.append(_result("Sales at zero, visits continue", "fail", lost,
                       f"{result_name.capitalize()} dropped to 0 while visits continued: usually a tracking outage. "
                       "Fix it in the site export, or set the modelling window to leave those days out.",
                       f"No {SALES_ZERO_RUN}+ days in a row of 0 {result_name} while the site has visits"))

    blocked = []
    if dq_report is not None and len(dq_report):
        row = dq_report[dq_report["check"] == "Currency and units"]
        if len(row) and (row["status"] == "fail").any():
            blocked = [f"{int(row['issues'].iloc[0])} problem(s) in the latest exports (see Data health)"]
    out.append(_result("Amounts not converted", "fail", blocked,
                       "Add the missing exchange rates (or fix the currency codes) and run again: the newest exports "
                       "can't be used until every amount is in the reporting currency.",
                       "Every amount is in the reporting currency"))

    key = ["date", "platform"] + (["account"] if "account" in ads.columns else []) + ["campaign"]
    dup_ads = ads[ads.duplicated(subset=key, keep=False)].drop_duplicates(subset=key)
    dup_site = site[site.duplicated(subset=["date", "platform"], keep=False)].drop_duplicates(subset=["date", "platform"])
    dups = ([f"{r['platform']} {r['campaign']} {r['date']:%Y-%m-%d}" for _, r in dup_ads.iterrows()]
            + [f"{r['platform']} {r['date']:%Y-%m-%d}" for _, r in dup_site.iterrows()])
    out.append(_result("Duplicate rows", "fail", dups,
                       "These days would be counted twice. On the Run page, approve the duplicate fix (or remove the "
                       "extra rows from the export).", "Each day and campaign appears once"))

    # --- WARN ------------------------------------------------------------------------------------
    unfinished = [] if incomplete is None or not len(incomplete) else [
        f"{r['platform']} {pd.Timestamp(r['date']):%Y-%m-%d}: {r['reason']}" for _, r in incomplete.iterrows()]
    out.append(_result("Recent days left out" if not use_incomplete else "Recent days used anyway", "warn", unfinished,
                       ("Nothing to do: they are used automatically once a later export completes them. To use them "
                        "now, switch on 'Use the unfinished recent days anyway' on the Run page.") if not use_incomplete else
                       ("You chose to use them: the newest days may still be missing sales or spend, which looks like "
                        "a drop at the end. Switch it off on the Run page to leave them out."),
                       "The newest days are complete (pulled after the day ended, sales no longer coming in)"))
    n_weeks = len(full_weeks)
    out.append(_result("Short history", "warn", [f"{n_weeks} full weeks"] if n_weeks < LIMITS["history"]["red"] else [],
                       "With under a year, seasonality and holidays are hard to tell apart from the ads' effect. "
                       "Add older exports if you have them.", "At least 52 weeks of data"))

    spend = ads.pivot_table(index="date", columns="campaign", values="spend", aggfunc="sum").reindex(days).fillna(0)
    in_full = weeks.isin(full_weeks).to_numpy()
    weekly = spend[in_full].groupby(weeks[in_full].to_numpy()).sum()
    share = spend.sum() / max(spend.to_numpy().sum(), 1e-9)
    main = [c for c in spend.columns if share[c] > MAIN_SHARE and (weekly[c] > 0).sum() >= 4]
    flat = []
    for c in main:
        cv = weekly[c].std() / weekly[c].mean()          # over every full week, as the trust check measures it
        if cv < LIMITS["spend_variation"]["amber"]:
            flat.append(f"{c.replace('_', ' ')}: moves only about {cv:.0%} week to week")
    out.append(_result("Spend barely varies", "warn", flat,
                       "Spend that hardly changes leaves the models little to learn from, so their answers lean more on assumptions. Vary it on purpose (e.g. a "
                       "budget test: Experiments page) to get a clear answer.",
                       "Each main campaign's weekly spend moves enough to learn from"))

    pairs = []
    corr = weekly[main].corr() if len(main) > 1 else pd.DataFrame()
    for i, a in enumerate(main):
        for b in main[i + 1:]:
            if corr.loc[a, b] > LIMITS["moves_with_another_channel"]["amber"]:
                pairs.append(f"{a} and {b}: {corr.loc[a, b]:.2f}")
    out.append(_result("Channels move together", "warn", pairs,
                       "Their spend rises and falls together, so the models can't tell their effects apart. Consider "
                       "grouping them, or change one on its own for a few weeks.",
                       "No two main campaigns' weekly spend moves in lockstep"))

    claimed_col = {"revenue": "conv_value", "transactions": "conversions"}.get(target_column)
    look_alike = []
    if claimed_col and claimed_col in ads.columns and ads[claimed_col].notna().any():
        claimed = ads.groupby("date")[claimed_col].sum(min_count=1).reindex(days)
        both = y.notna() & claimed.notna() & (y > 0)
        close = (abs(claimed[both] - y[both]) <= LOOKS_LIKE_PLATFORM * y[both])
        if both.sum() >= 28 and close.mean() >= ON_MOST_DAYS:
            look_alike = [f"{close.mean():.0%} of days within {LOOKS_LIKE_PLATFORM:.0%} of the platforms' claim"]
    out.append(_result("Sales look like platform conversions", "warn", look_alike,
                       "TrueMix's target must come from your own site or sales system: platforms count every sale "
                       "they touched, so the models would credit ads with too much. Upload the GA4 or shop export.",
                       f"Your {result_name} figures come from your own site, not from the ad platforms"))
    pq = promotion_questions if promotion_questions is not None else pd.DataFrame(columns=["week", "status"])
    weeks = [f"week of {_day(r['week'])}: " + ("not sure" if r["status"] == "not_sure" else "waiting")
             for _, r in pq.sort_values("week").iterrows()]
    out.append(_result("Promotions to confirm", "warn", weeks,
                       "Your analytics team confirms these on the Run page (TrueMix on their PC): a sale, or something else? Until then the models "
                       "use the promotions file as it is, and an unrecorded sale's extra sales go to the ads.",
                       "Every week that looks like an unrecorded sale (or a sale that didn't run) is confirmed"))
    return pd.DataFrame(out)


def _plural(name):
    return name if name in ("revenue", "sales") else name + "s"


def gate(client, target=None, save=True):
    """Run every check on the client's clean tables; save them (contract `readiness`). Returns the table."""
    target, info = choose_target(client, target)
    try:
        dq = load_table(client, "dq_report")
    except FileNotFoundError:
        dq = None
    incomplete, used = left_out(client)
    try:
        questions = load_table(client, "promotion_questions")
    except FileNotFoundError:
        questions = None
    table = assess(load_table(client, "ads_daily"), load_table(client, "site_daily"), info["column"],
                   modelling_window(client), dq, _plural(info.get("result_name", "sale")), incomplete, used, questions)
    table.insert(0, "target", target)
    if save:
        save_rows(table, client, "readiness", keys=("target",))
    return table


def require(client, target=None):
    """Every model calls this before fitting: raises a plain UserError when any FAIL check fails."""
    table = gate(client, target)
    failed = table[table["status"] == "fail"]
    if len(failed):
        lines = [f"- {r['check']}: {r['example']}\n  Fix: {r['fix']}" for _, r in failed.iterrows()]
        raise UserError("The data isn't ready to model, so no model was run:\n" + "\n".join(lines))
    return table


if __name__ == "__main__":
    import sys
    client = client_from_command_line()
    table = gate(client, sys.argv[2] if len(sys.argv) > 2 else None)
    for _, r in table.iterrows():
        print(f"  {r['status'].upper():5} {r['check']}" + (f": {r['example']}" if r["rows"] else ""))
        if r["fix"]:
            print(f"        Fix: {r['fix']}")
