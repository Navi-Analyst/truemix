"""
test_planner.py: a concrete test plan for every channel (Planning; owner's decision 2026-12-20).

When the models can't settle a channel, the answer is new information, not a cleverer model. This turns
"Don't move money yet" and "the models are unsure" into a plan a marketing team can run:

  holdout       ads off for part of the audience or regions for 4 weeks. Measures the return per $1
                (what the channel earns overall). Chosen when the models are unsure about that.
  budget test   spend raised or cut by 30% for 6 weeks, other channels kept steady. Measures what the NEXT
                dollar brings back. Chosen when the advice hinges on whether the next $1 pays back.
  measure the move   the advice already says grow or trim: making that 10% move and holding it steady for
                6 weeks is itself a small budget test, at no extra cost.
  none          the models already agree and nothing is on the line.

For each: the first suitable weeks after the latest data (skipping the business calendar's holiday periods),
the spend change, the expected sales change as a range across the models, what the test would settle
(the models' range today) and, where a "what if" run exists (trust_whatif), how much narrower it would get.

Reads saved tables only (model_results, model_fit, channel_advice, trust_check, trust_whatif, lift_tests,
ads_daily) and the business profile; writes `test_plan`. Light: runs in the refresh and in the app.

Run:  python -m src.planning.test_planner [client] [target]
"""

import numpy as np
import pandas as pd

from src.core.paths import client_from_command_line
from src.core.profiles import break_even, choose_target, is_holiday, load_profile
from src.core.tables import data_version, load_table, save_rows

# Test designs (conventions, not tuned; a power check per channel is a later step).
HOLDOUT_SHARE, HOLDOUT_WEEKS = 0.10, 4          # ads off for 10% of the audience or regions, 4 weeks (as the demo's tests)
BUDGET_STEP, BUDGET_WEEKS = 0.30, 6             # spend +/-30% for 6 weeks (the trust check's advice: 30% for 4-6 weeks)
MOVE_STEP = 0.10                                # the advice's own move (grow or trim up to 10%)
RECENT_DAYS = 90                                # "today's spend" = the last 90 days, like the advice
OLD_DATA_DAYS = 92                              # data that end longer ago than this: refresh before scheduling a test
UNSURE_CHECKS = ("models_disagree", "data_taught_little", "wide_ranges")

TESTS = {"holdout": "Holdout", "budget_test": "Budget test", "measure_move": "Measure the move", "none": "No test needed now"}


def _models(client, target):
    """The models with results from today's data, without check-only runs (an uncalibrated twin when its
    calibrated run is current), as on every page."""
    fit = _optional(client, "model_fit", target)
    if fit.empty:
        return []
    fit = fit[(fit["target"] == target) & (fit["data_version"].astype(str) == data_version(client))]
    models = set(fit["model"])
    return sorted(m for m in models
                  if not (m.endswith(("_uncalibrated", "_uncalibrated_long")) and m.split("_uncalibrated")[0] in models))


def first_clean_weeks(after, weeks, profile):
    """The first block of `weeks` Monday-Sunday weeks starting after `after` (a Sunday counts as the end of its
    week) with no holiday-period day."""
    start = pd.Timestamp(after) + pd.Timedelta(days=7 - pd.Timestamp(after).day_of_week)     # next Monday
    for _ in range(60):
        days = pd.date_range(start, periods=7 * weeks)
        bad = [d for d in days if is_holiday(d, profile)]
        if not bad:
            return start, days[-1]
        start = max(bad) + pd.Timedelta(days=7 - max(bad).day_of_week)                   # the Monday after
    return start, start + pd.Timedelta(days=7 * weeks - 1)


def data_too_old(client, today=None):
    """The data's last day when it is too long ago to schedule a test from (marketing review 2026-12-25 #5), else None."""
    ads = load_table(client, "ads_daily")
    if ads.empty:
        return None
    last = pd.to_datetime(ads["date"]).max()
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    return last if (today - last).days > OLD_DATA_DAYS else None


def plan(client, target=None, save=True):
    """One row per channel that spent in the last 90 days, most useful first. Returns the table."""
    target, info = choose_target(client, target)
    profile = load_profile(client)
    models = _models(client, target)
    if not models:
        return pd.DataFrame()
    results = load_table(client, "model_results")
    results = results[(results["target"] == target) & results["model"].isin(models)]
    advice = _optional(client, "channel_advice", target)
    advice = advice.set_index("campaign") if len(advice) else advice
    checks = _optional(client, "trust_check", target)
    tests = _optional(client, "lift_tests", target)
    whatif = _optional(client, "trust_whatif", target)
    if len(whatif) and "data_version" in whatif:
        whatif = whatif[whatif["data_version"].astype(str) == data_version(client)]
    ads = load_table(client, "ads_daily")
    last = ads["date"].max()
    recent = ads[ads["date"] > last - pd.Timedelta(days=RECENT_DAYS)].groupby("campaign")["spend"].sum()
    weekly = recent / RECENT_DAYS * 7
    share = recent / recent.sum()
    be = break_even(client, target)["value"]                        # None when the target isn't money
    unsure = set(checks.loc[checks["check"].isin(UNSURE_CHECKS) & (checks["status"] != "green"), "campaign"]) \
        if len(checks) else set()
    held_out = set(tests.loc[tests["test_type"] == "holdout", "campaign"]) if len(tests) else set()
    budget_tested = set(tests.loc[tests["test_type"] == "budget_change", "campaign"]) if len(tests) else set()

    rows = []
    for c, r in results.groupby("campaign"):
        if weekly.get(c, 0) <= 0:
            continue                                               # paused: nothing to test now
        avg = (r["roi_low"].min(), float(r["roi"].median()), r["roi_high"].max())
        nxt = (r["mroi_low"].min(), float(r["mroi"].median()), r["mroi_high"].max())
        verdict = advice["verdict"].get(c, "keep") if len(advice) else "keep"
        straddles = be is not None and nxt[0] < be < nxt[2]
        avg_open = c in unsure and c not in held_out
        width = lambda rng: np.log(max(rng[2], 1e-6) / max(rng[0], 1e-6)) if rng[0] > 0 else np.log(max(rng[2], 1e-6) / 0.05)

        also = ""
        if avg_open:
            # Unsure what the channel earns overall: a holdout first (as the "what would help most" list ranks it).
            kind, step, weeks, measure, now = "holdout", -HOLDOUT_SHARE, HOLDOUT_WEEKS, "average", avg
            score = share[c] * width(avg) + (0.5 if verdict == "wait" else 0)
            if verdict in ("grow", "trim"):
                also = (f"After it, make the advised {'increase' if verdict == 'grow' else 'cut'} (up to 10%) and "
                        f"hold it steady for {BUDGET_WEEKS} weeks: that measures the next $1 too.")
            elif straddles and c not in budget_tested:
                also = "Then a budget test would show whether the next $1 pays back."
        elif verdict in ("grow", "trim"):
            kind = "measure_move"
            step = MOVE_STEP if verdict == "grow" else -MOVE_STEP
            weeks, measure, now = BUDGET_WEEKS, "next-dollar", nxt
            score = 0.5 * share[c] * width(nxt)
        elif (straddles or verdict == "wait") and c not in budget_tested:
            step = BUDGET_STEP if (be is not None and nxt[1] >= be) else -BUDGET_STEP
            kind, weeks, measure, now = "budget_test", BUDGET_WEEKS, "next-dollar", nxt
            score = share[c] * width(nxt) + (0.5 if verdict == "wait" else 0)
        else:
            kind, step, weeks, measure, now, score = "none", 0.0, 0, "next-dollar", nxt, 0.0

        spend_change = step * weekly[c] * weeks                          # total over the test, signed
        per_dollar = avg if kind == "holdout" else nxt                   # a holdout loses the AVERAGE return
        change = sorted(spend_change * v for v in per_dollar)            # a cut flips low and high
        after = (np.nan, np.nan)
        if kind == "holdout" and len(whatif):
            w = whatif[(whatif["channel"] == c) & (whatif["measure"] == "average ROI")]
            if len(w):
                after = (float(w["after_low"].iloc[0]), float(w["after_high"].iloc[0]))
        rows.append({
            "target": target, "campaign": c, "platform": r["platform"].iloc[0], "test": kind,
            "design": _design(kind, step, weeks),
            "start_date": pd.NaT, "end_date": pd.NaT, "weeks": weeks,
            "spend_change": spend_change, "sales_change_low": change[0], "sales_change_mid": spend_change * per_dollar[1],
            "sales_change_high": change[2], "measure": measure,
            "now_low": now[0], "now_mid": now[1], "now_high": now[2], "after_low": after[0], "after_high": after[1],
            "verdict": verdict, "spend_share": share[c], "also": also, "score": round(score, 3),
            "data_version": data_version(client)})
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    table = table.sort_values(["score", "spend_share"], ascending=False).reset_index(drop=True)
    table.insert(1, "rank", range(1, len(table) + 1))
    _schedule(table, max(last, pd.Timestamp.today().normalize()), profile)
    if save:
        save_rows(table, client, "test_plan", keys=("target",))
    return table


def _schedule(table, after, profile):
    """Dates for each test. Holdouts use separate random slices of the audience, so they can run side by side
    from the first suitable weeks. Budget changes can't: two channels changing at once can't be told apart,
    so budget tests and advised moves run one after another, most useful first."""
    next_free = after
    for i, r in table.iterrows():
        if r["test"] == "none":
            continue
        start, end = first_clean_weeks(after if r["test"] == "holdout" else next_free, r["weeks"], profile)
        table.at[i, "start_date"], table.at[i, "end_date"] = start, end
        if r["test"] != "holdout":
            next_free = end


def _design(kind, step, weeks):
    if kind == "holdout":
        return (f"Switch the ads off for {HOLDOUT_SHARE:.0%} of your audience or regions (chosen at random, a separate slice for each channel) "
                f"for {weeks} weeks; keep everything else as usual.")
    if kind == "budget_test":
        return (f"{'Raise' if step > 0 else 'Cut'} its budget by {abs(step):.0%} for {weeks} weeks and keep the "
                f"other channels steady.")
    if kind == "measure_move":
        return (f"Make the advised move ({'+' if step > 0 else '-'}{abs(step):.0%}) and hold it steady for {weeks} "
                f"weeks; TrueMix reads the result at the next refreshes.")
    return "The models already agree enough for today's decision."


def _optional(client, name, target):
    try:
        t = load_table(client, name)
    except FileNotFoundError:
        return pd.DataFrame()
    return t[t["target"] == target] if "target" in t else t


def show(table, say=print):
    if table.empty:
        say("No test plan: no model results for today's data yet.")
        return
    for _, r in table.iterrows():
        when = "" if r["test"] == "none" else f" ({r['start_date']:%d %b %Y} to {r['end_date']:%d %b %Y})"
        say(f"{r['rank']}. {r['campaign']}: {TESTS[r['test']]}{when}")
        say(f"   {r['design']}")
        if r["test"] != "none":
            say(f"   Spend change {r['spend_change']:+,.0f}; expected result change {r['sales_change_low']:+,.0f} to "
                f"{r['sales_change_high']:+,.0f}. Settles the {r['measure']} return: models say "
                f"{r['now_low']:.2f}-{r['now_high']:.2f} today"
                + (f", about {r['after_low']:.2f}-{r['after_high']:.2f} after the test" if pd.notna(r["after_low"]) else "")
                + ".")
        if r["also"]:
            say(f"   {r['also']}")


if __name__ == "__main__":
    import sys
    client = client_from_command_line()
    show(plan(client, sys.argv[2] if len(sys.argv) > 2 else None))
