"""
spend.py: a campaign's spend level today and the most it has ever had (2026-12-20; moved from
planning/optimizer.py so the budget planner and the explanations use exactly the same figures).
"""

import pandas as pd

from src.core.profiles import modelling_window
from src.core.tables import load_table

RECENT_DAYS = 91           # "today's spend" = the same window as the next-dollar return
SEEN_WINDOW = 28           # highest spend seen = highest 4-week average daily spend


def spend_today_and_seen(client):
    """Per campaign: average daily spend over the last 91 days, and the highest 4-week average."""
    ads = load_table(client, "ads_daily")
    ads["date"] = pd.to_datetime(ads["date"])
    start, end = modelling_window(client)
    if start is not None:
        ads = ads[ads["date"] >= start]
    if end is not None:
        ads = ads[ads["date"] <= end]
    daily = ads.pivot_table(index="date", columns="campaign", values="spend", aggfunc="sum")
    daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max())).fillna(0)
    today = daily.tail(RECENT_DAYS).mean()
    seen = daily.rolling(SEEN_WINDOW).mean().max()
    platform = ads.groupby("campaign")["platform"].first()
    return pd.DataFrame({"platform": platform, "today": today, "seen": seen})
