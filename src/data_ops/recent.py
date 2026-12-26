"""
recent.py: the last days of the data that aren't finished yet (data reliability, phase 4).

Two ways the newest days mislead a model, both looking like a sudden drop at the very end:
1. **Pulled too early.** An export pulled before the day ended holds only part of that day (a report run at
   10:00 has 10 hours of spend and sales). A day counts as unfinished when the pull that supplied it (pulls.py:
   the newest pull of that day) happened before the day ended in the business's time zone (settings.json ->
   "time_zone", e.g. "America/Chicago"; default: this computer's zone). Days are checked from the newest backwards.
2. **Sales still coming in.** Even a finished day keeps gaining sales for a while in some systems (processing
   delays, late orders). Counting back from the last day, a day whose revenue or orders are under half of a usual
   same weekday (median of the 8 weeks before) while ad spend that day is normal is treated as still arriving.
At most 7 days are ever set aside, and only at the END of the data: a dip in the middle is never touched (that is
the checks' job).

The days found are saved as the standard table `incomplete_days` (date, platform, reason). The models leave them
out by default (their window ends the day before; measurement/readiness.py, prepare.py) and the screens say which
days and why. settings.json -> "use_incomplete_days": true uses them anyway (the Run page's switch).
"""

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

MAX_DAYS = 7               # never set aside more than a week
STILL_ARRIVING = 0.5       # under half of a usual same weekday...
SPEND_NORMAL = 0.5         # ...while ad spend is at least half of usual (so it isn't just a quiet day)
LOOKBACK_WEEKS = 8
COLUMNS = ["date", "platform", "reason"]


def time_zone(settings):
    """The business's time zone: settings.json "time_zone" if it's a valid name, else this computer's zone."""
    name = (settings or {}).get("time_zone")
    if name:
        try:
            return ZoneInfo(str(name))
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.now().astimezone().tzinfo


def day_end_utc(day, tz):
    """The moment `day` ends in time zone `tz`, in UTC without a zone label (how pull times are stored)."""
    end = pd.Timestamp(day).normalize() + pd.Timedelta(days=1)
    return end.tz_localize(tz).tz_convert("UTC").tz_localize(None)


def pulled_too_early(df, tz):
    """Days at the end of each platform's data whose newest pull came before the day ended.
    df: rows with date, platform and _pulled_at (pulls.py). Returns rows for `incomplete_days`."""
    out = []
    if df is None or df.empty or "_pulled_at" not in df.columns:
        return out
    for platform, g in df.dropna(subset=["date"]).groupby("platform"):
        pulled = g.groupby("date")["_pulled_at"].max().sort_index(ascending=False)
        for day, when in list(pulled.items())[:MAX_DAYS]:
            if pd.isna(when) or when >= day_end_utc(day, tz):
                break
            local = pd.Timestamp(when).tz_localize("UTC").tz_convert(tz)
            out.append({"date": day, "platform": platform,
                        "reason": f"pulled at {local:%H:%M} on {local:%d %b %Y} (local time), before the day ended"})
    return out


def still_arriving(site, ads):
    """Days at the very end whose revenue or orders are far below a usual same weekday while spend is normal."""
    out = []
    if site is None or site.empty:
        return out
    spend = ads.groupby("date")["spend"].sum() if ads is not None and len(ads) else pd.Series(dtype=float)
    for col, word in (("revenue", "revenue"), ("transactions", "orders")):
        if col not in site.columns or site[col].isna().all():
            continue
        y = site.groupby("date")[col].sum(min_count=1).dropna().sort_index()
        if len(y) < 7 * LOOKBACK_WEEKS:
            continue
        found = []
        for day in list(y.index[::-1])[:MAX_DAYS]:
            before = y[(y.index < day) & (y.index >= day - pd.Timedelta(weeks=LOOKBACK_WEEKS))
                       & (y.index.day_of_week == day.day_of_week) & ~y.index.isin(found)]
            usual = before.median() if len(before) >= 4 else None
            if not usual or usual <= 0 or y[day] >= STILL_ARRIVING * usual:
                break
            if len(spend):
                usual_spend = spend[(spend.index < day) & (spend.index >= day - pd.Timedelta(weeks=LOOKBACK_WEEKS))
                                    & (spend.index.day_of_week == day.day_of_week)].median()
                if day in spend.index and usual_spend > 0 and spend[day] < SPEND_NORMAL * usual_spend:
                    break                                      # spend fell too: a real quiet day, not missing sales
            found.append(day)
            platform = site.loc[site["date"] == day, "platform"].iloc[0]
            out.append({"date": day, "platform": platform,
                        "reason": f"{word} so far is {y[day] / usual:.0%} of a usual {day:%A}: probably still coming in"})
    return out


def find(ads, site, tz):
    """Every unfinished day at the end of the data, one row per date and platform (first reason kept)."""
    rows = pulled_too_early(ads, tz) + pulled_too_early(site, tz) + still_arriving(site, ads)
    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    return pd.DataFrame(rows).drop_duplicates(subset=["date", "platform"]).sort_values(["date", "platform"],
                                                                                       ignore_index=True)


def describe(table):
    """One plain sentence for the screens."""
    if table is None or table.empty:
        return ""
    days = pd.to_datetime(table["date"])
    span = (f"{days.min():%d %b %Y}" if days.nunique() == 1 else f"{days.min():%d %b} to {days.max():%d %b %Y}")
    return (f"{days.nunique()} recent day(s) left out ({span}): " + "; ".join(
        f"{r['platform']} {pd.Timestamp(r['date']):%d %b}: {r['reason']}" for _, r in table.iterrows()) + ".")
