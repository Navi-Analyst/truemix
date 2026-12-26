"""
prepare.py: the shared input step for every model in the Measurement module.

Reads ONLY the standard tables ads_daily, site_daily and (if the client has it)
marketing_events, via load_table, and builds one modelling dataset, so all models
see exactly the same data:

  y         the target, one value per day (revenue or transactions, from site data;
            never from what the ad platforms report)
  spend     one column per campaign: daily spend
  controls  things that move sales apart from ads: trend, weekends,
            yearly seasonality, holiday periods (from the business profile),
            and promotions (the day's discount, 0.25 = 25% off) when provided.
            Without promotions a model credits the ads for sale-day spikes.
"""

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.profiles import choose_target, holiday_flags, load_profile, modelling_grain, modelling_window
from src.core.tables import data_version, load_table
from src.measurement import readiness

HOLDOUT_DAYS = 90        # the last ~3 months are hidden from the model to test its predictions
MIN_TRAIN_DAYS = 180     # refuse a window with less than ~6 months to learn from
WARN_DAYS = 365          # under a year, yearly seasonality can't be learnt properly
FOURIER_TERMS = 3        # how detailed the yearly seasonality shape can be


def build_inputs(client, target=None):
    target, target_info = choose_target(client, target)
    profile = load_profile(client)
    ads = load_table(client, "ads_daily")
    site = load_table(client, "site_daily")

    # Days covered by BOTH ad and site data, within the window chosen in settings.json (if any)
    incomplete, used = readiness.left_out(client)       # unfinished recent days (data_ops/recent.py)
    start, end = readiness.window(ads, site, modelling_window(client), None if used else incomplete)
    days = (end - start).days + 1
    if days < HOLDOUT_DAYS + MIN_TRAIN_DAYS:
        raise UserError(f"The modelling window {start:%Y-%m-%d} to {end:%Y-%m-%d} has {max(days, 0)} days. "
                         f"It needs at least {HOLDOUT_DAYS + MIN_TRAIN_DAYS} ({MIN_TRAIN_DAYS} to learn from "
                         f"plus {HOLDOUT_DAYS} hidden test days). Widen start_date / end_date in settings.json.")
    warnings = []
    if days < WARN_DAYS:
        warnings.append(f"The window is only {days} days. With less than a year, seasonality and "
                        f"holidays are hard to separate from the ads' effect: treat ROIs with extra caution.")
    readiness.require(client, target)     # the readiness gate (phase 3): no model fits data that fails it
    dates = pd.date_range(start, end, freq="D")

    spend = (ads.pivot_table(index="date", columns="campaign", values="spend", aggfunc="sum")
                .reindex(dates).fillna(0))
    # min_count=1: a day whose value is blank stays blank (and is reported below), never $0
    y = site.groupby("date")[target_info["column"]].sum(min_count=1).reindex(dates)
    if y.isna().any():
        raise UserError(f"The site data is missing {int(y.isna().sum())} day(s). "
                         f"Run the Data Ops pipeline and resolve the gaps first.")

    # Controls
    n = len(dates)
    day_of_year = dates.day_of_year.to_numpy()
    controls = pd.DataFrame(index=dates)
    controls["trend"] = np.arange(n) / n
    controls["weekend"] = (dates.day_of_week >= 5).astype(float)
    for k in range(1, FOURIER_TERMS + 1):
        controls[f"season_sin{k}"] = np.sin(2 * np.pi * k * day_of_year / 365.25)
        controls[f"season_cos{k}"] = np.cos(2 * np.pi * k * day_of_year / 365.25)
    controls = controls.join(holiday_flags(dates, profile))
    promos = _promotion_discount(client, dates)
    if promos is not None:
        controls["promotion_discount"] = promos
    controls = controls.join(_one_off_events(client, dates))

    inputs = {
        "client": client,
        "data_version": data_version(client),   # which version of the data these inputs came from
        "target": target,
        "target_info": target_info,
        "dates": dates,
        "y": y,
        "spend": spend,
        "controls": controls,
        "platform_of": ads.drop_duplicates("campaign").set_index("campaign")["platform"].to_dict(),
        "reported_value": ads.groupby("campaign")["conv_value"].sum(),   # what platforms claim
        "holdout_days": HOLDOUT_DAYS,
        "grain": "daily",
        "warnings": warnings,
    }
    return to_weekly(inputs) if modelling_grain(client) == "weekly" else inputs


HOLDOUT_WEEKS = 13       # weekly models hide the last 13 full weeks (about the same as 90 days)


def to_weekly(inputs):
    """The same inputs summed to Monday-Sunday weeks, for weekly models (e.g. Model 3).
      - Part-weeks at either end are DROPPED: summed, they would look like a crash (e.g. the last
        2 days of data would look like a week with 70% less revenue).
      - spend and the target are weekly sums; controls are weekly averages, so a holiday flag
        becomes the share of the week's days in the holiday, and promotions the week's average discount.
      - The weekend flag drops out (every week has one weekend).
    Each week is dated by its Monday. Inputs that are already weekly come back unchanged."""
    if inputs["grain"] == "weekly":
        return inputs
    dates = inputs["dates"]
    week = dates.to_period("W").start_time
    days = pd.Series(1, index=dates).groupby(week).sum()
    full = days[days == 7].index
    weekly = lambda table, how: getattr(table.groupby(week), how)().loc[full]
    return {**inputs,
            "dates": pd.DatetimeIndex(full),
            "y": weekly(inputs["y"], "sum"),
            "spend": weekly(inputs["spend"], "sum"),
            "controls": weekly(inputs["controls"].drop(columns=["weekend"], errors="ignore"), "mean"),
            "holdout_days": HOLDOUT_WEEKS * 7,
            "holdout_periods": HOLDOUT_WEEKS,
            "grain": "weekly",
            "part_weeks_dropped": int((days < 7).sum())}


def _one_off_events(client, dates):
    """Each one-off event (marketing_events rows with event_type "one_off": a launch, outage, stock-out, or a week
    marked by the trust check's "what if") becomes its own 0/1 control, named event_<name>, so the models stop
    explaining that period with ads. Empty if there are none."""
    try:
        events = load_table(client, "marketing_events")
    except FileNotFoundError:
        return pd.DataFrame(index=dates)
    events = events[events["event_type"] == "one_off"]
    out = pd.DataFrame(index=dates)
    for name, g in events.groupby("name"):
        out[f"event_{name}"] = dates.isin(g["date"]).astype(float)
    return out.loc[:, out.sum() > 0]


def _promotion_discount(client, dates):
    """The day's promotion discount as a share (0.25 = 25% off), 0 on normal days.
    None if this client has no marketing_events table or no promotions in it."""
    try:
        events = load_table(client, "marketing_events")
    except FileNotFoundError:
        return None
    promos = events[events["event_type"] == "promotion"]
    if promos.empty:
        return None
    return (promos.groupby("date")["value"].max() / 100).reindex(dates).fillna(0).to_numpy()


def adstock(x, decay):
    """Carry-over: part of each day's ad effect lingers into the next days.
    decay 0.3 means 30% of yesterday's effect carries into today."""
    out = np.zeros(len(x))
    carry = 0.0
    for t, value in enumerate(x):
        carry = value + carry * decay
        out[t] = carry
    return out
