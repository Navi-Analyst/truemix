"""
optimizer.py: the budget planner (roadmap 6). Splits the SAME total budget across campaigns.

What it does, in plain words:
  1. Today's spend per campaign = its average daily spend over the last 91 days.
  2. Limits per campaign (guardrails): at most +/-30% from today, never above the highest
     4-week spend it has had (the curves know nothing beyond that), at most 60% of the total,
     any minimum the client set, and no move at all for campaigns marked "Don't move money yet".
  3. For each model: move slices of money from one campaign to another while that raises the
     total result on the model's own response curves (shrinking slices, so it ends precisely).
  4. Consensus plan: the same, but a move is kept only if EVERY model predicts a gain
     (it maximises the gain of the most pessimistic model).

Reads only saved tables: response_curves, model_fit, ads_daily, channel_advice (or trust_check).
Writes: results/budget_plan.csv (amounts are per day; expected_change is in the target's units).

Run:  python -m src.planning.optimizer [client] [target] [--extra=0.05]
      (--extra: where should 5% more budget go? Only additions, no campaign is cut.
       --extra=-0.05: a 5% budget cut, only cuts: docs/benchmarks/2026-12-23-budget-cut-plan.md)
Design and pass marks: docs/benchmarks/2026-12-16-budget-planner-plan.md
"""

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line, client_paths
from src.core.profiles import choose_target, guardrails
from src.core.tables import data_version, load_table, save_rows

from src.core.spend import RECENT_DAYS, SEEN_WINDOW, spend_today_and_seen  # noqa: F401 (shared; names kept here)
CONSENSUS = "consensus"
LIMIT_WORDS = {
    "locked": "kept as is: don't move money yet",
    "user_lock": "kept as is: your setting",
    "up": "hit its +{up}% limit",
    "down": "hit its -{down}% limit",
    "seen": "hit the highest spend it has had",
    "share": "hit the {share}% share limit",
    "floor": "hit its minimum",
    "cut": "hit its largest cut ({cut}%)",
}


# ---------------------------------------------------------------- the search (no file access)
def _search(score, start, lo, hi, allowed=None):
    """Move money between campaigns while `score` rises. Each round tries every pair
    (take from i, give to j) at the current slice size and makes the best move; the slice
    shrinks from 10% of the average campaign down to $1 a day. Total spend never changes.
    allowed[i][j] = False forbids moving money from campaign i to campaign j."""
    s = np.array(start, float)
    best_score = score(s)
    step = 0.10 * s.mean() if s.mean() > 0 else 1.0
    n = len(s)
    while step >= 1.0:
        moved = True
        while moved:
            moved, best = False, None
            for i in range(n):
                room_down = s[i] - lo[i]
                if room_down <= 1e-9:
                    continue
                for j in range(n):
                    if i == j or hi[j] - s[j] <= 1e-9 or (allowed is not None and not allowed[i][j]):
                        continue
                    d = min(step, room_down, hi[j] - s[j])
                    trial = s.copy()
                    trial[i] -= d
                    trial[j] += d
                    value = score(trial)
                    if value > best_score + 1e-6 and (best is None or value > best[0]):
                        best = (value, trial)
            if best is not None:
                best_score, s = best
                moved = True
        step /= 2
    return s


def sure_moves(ranges):
    """Which moves every model is sure about: from campaign i to campaign j only if, under every
    model, j's whole next-dollar range is above i's whole range.
    ranges: {model: (lows, highs)}, one value per campaign."""
    ok = None
    for lows, highs in ranges.values():
        lows, highs = np.asarray(lows, float), np.asarray(highs, float)
        this = lows[None, :] > highs[:, None]            # [i, j]: j's low above i's high
        ok = this if ok is None else ok & this
    return ok


def plan(curves, start, lo, hi, ranges=None, base_spend=None):
    """One plan per model plus the consensus plan.
    curves: {model: [one function per campaign: daily spend -> daily result]}.
    ranges: {model: (next-dollar lows, highs)} to allow only moves every model is sure about (else None).
    base_spend: the split gains are measured against (default: start; with extra budget: today's split).
    Returns {plan name: recommended daily spend per campaign}."""
    start = np.asarray(start, float)
    allowed = lambda models: sure_moves({m: ranges[m] for m in models}) if ranges else None

    def total(model, s):
        return sum(f(x) for f, x in zip(curves[model], s))

    base_spend = start if base_spend is None else np.asarray(base_spend, float)
    base = {m: total(m, base_spend) for m in curves}
    plans = {m: _search(lambda s, m=m: total(m, s), start, lo, hi, allowed([m])) for m in curves}
    plans[CONSENSUS] = _search(lambda s: min(total(m, s) - base[m] for m in curves), start, lo, hi,
                               allowed(list(curves)))
    return plans


def curve_function(points):
    """A response curve (spend, contribution rows) as a function, read in straight lines between points."""
    points = points.sort_values("spend")
    x, y = points["spend"].to_numpy(float), points["contribution"].to_numpy(float)
    return lambda s: float(np.interp(s, x, y))


# ---------------------------------------------------------------- inputs from saved tables
def dont_move(client, target):
    """Campaigns the What to do page marks "Don't move money yet" (a red trust light)."""
    try:
        advice = load_table(client, "channel_advice")
        advice = advice[advice["target"] == target]
        if len(advice):
            return set(advice.loc[advice["verdict"] == "wait", "campaign"])
    except FileNotFoundError:
        pass
    try:
        checks = load_table(client, "trust_check")
    except FileNotFoundError:
        return set()
    checks = checks[(checks["target"] == target) & (checks["level"] == "channel")]
    return set(checks.loc[checks["status"] == "red", "campaign"])


def current_models(client, target, voters):
    """The voting models with results made from today's data."""
    fit = load_table(client, "model_fit")
    version = data_version(client)
    fit = fit[(fit["target"] == target) & (fit["data_version"] == version)]
    return [m for m in voters if m in set(fit["model"])]


CAMPAIGN_KEYS = {"lock", "max_increase", "max_decrease"}


def campaign_limits(rules, campaign):
    """(largest increase, largest decrease) allowed for one campaign, as shares (0.1 = 10%):
    the campaign's own setting if the user gave one, else the general max_change."""
    own = rules.get("campaigns", {}).get(campaign, {})
    return float(own.get("max_increase", rules["max_change"])), float(own.get("max_decrease", rules["max_change"]))


def check_campaign_rules(rules, campaigns):
    """Plain-English errors for per-campaign settings that can't be used."""
    own = rules.get("campaigns", {}) or {}
    unknown = set(own) - set(campaigns)
    if unknown:
        raise UserError(f"Your limits name campaign(s) that have no spend in the data: {sorted(unknown)}.")
    for c, r in own.items():
        bad = set(r) - CAMPAIGN_KEYS
        if bad:
            raise UserError(f"Limits for {c}: unknown setting(s) {sorted(bad)}. Known: {sorted(CAMPAIGN_KEYS)}.")
        for key in ("max_increase", "max_decrease"):
            if key in r and not 0 <= float(r[key]) <= 1:
                raise UserError(f"Limits for {c}: '{key}' should be a share between 0 and 1 (0.2 = 20%), not {r[key]}.")


def cut_limit(rules, campaign, cut):
    """Largest decrease in a budget cut (cut = 0.05 for 5%): the user's own setting if given, else the larger
    of the general limit and twice the cut (plan 2026-12-23)."""
    own = rules.get("campaigns", {}).get(campaign, {})
    return float(own["max_decrease"]) if "max_decrease" in own else min(1.0, max(float(rules["max_change"]), 2 * cut))


def limits(spend, rules, locked, extra=0.0):
    """Lowest and highest daily spend allowed per campaign, and the reason for each limit.
    extra: added budget as a share of today's total (0.05 = 5% more); then no campaign is cut.
    A negative extra is a budget cut (-0.05 = 5% less); then no campaign gets more."""
    today = spend["today"].to_numpy(float)
    total = today.sum() * (1 + extra)
    check_campaign_rules(rules, spend.index)
    ups, downs = zip(*[campaign_limits(rules, c) for c in spend.index]) if len(today) else ((), ())
    ups, downs = np.array(ups), np.array(downs)
    if extra < 0:
        cuts = np.array([cut_limit(rules, c, -extra) for c in spend.index])
        lo_parts = {"cut": today * (1 - cuts)}
        hi_parts = {"no_raise": today.copy()}
    else:
        lo_parts = {"down": today * (1 - downs)} if extra == 0 else {"no_cut": today.copy()}
        hi_parts = {"up": today * (1 + ups), "share": np.full(len(today), rules["max_share"] * total)}
        if rules.get("stay_within_spend_seen", True):
            hi_parts["seen"] = spend["seen"].to_numpy(float)
    floors = rules.get("floors", {}) or {}
    unknown = set(floors) - set(spend.index)
    if unknown:
        raise UserError(f"Guardrail floors name campaign(s) with no spend: {sorted(unknown)}.")
    lo_parts["floor"] = np.array([float(floors.get(c, 0)) for c in spend.index])
    lo = np.max(list(lo_parts.values()), axis=0)
    hi = np.min(list(hi_parts.values()), axis=0)
    # Never force a change just because today's spend is already outside a limit.
    lo, hi = np.minimum(lo, today), np.maximum(hi, today)
    user_locked = {c for c, r in (rules.get("campaigns", {}) or {}).items() if r.get("lock")}
    for k, c in enumerate(spend.index):
        if c in locked or c in user_locked or today[k] <= 0:
            lo[k] = hi[k] = today[k]
    if extra < 0 and lo.sum() > total + 1:
        room = 1 - lo.sum() / today.sum()
        raise UserError(f"Your limits allow a cut of only {room:.1%}. Cut less, unlock a campaign or allow bigger "
                        "decreases.")
    if hi.sum() < total - 1:
        room = hi.sum() / today.sum() - 1
        raise UserError(f"Your limits leave room for only {room:.1%} more budget. Add less, unlock a campaign "
                        "or allow bigger increases.")
    return lo, hi, lo_parts, hi_parts


def spread(today, lo, hi, total):
    """Spread a new total in proportion to today's budgets, within each campaign's limits
    (what a manager would do without a model). Money a capped campaign can't take goes to the others."""
    s = np.clip(np.asarray(today, float).copy(), lo, hi)
    for _ in range(50):
        left = total - s.sum()
        free = (s < hi - 1e-9) & (np.asarray(today) > 0)
        if left <= 1e-6 or not free.any():
            break
        add = left * np.asarray(today)[free] / np.asarray(today)[free].sum()
        s[free] = np.minimum(s[free] + add, hi[free])
    return s


def cut_spread(today, lo, hi, total):
    """Take a smaller total out in proportion to today's budgets, within each campaign's limits (the even cut).
    Money a campaign at its largest cut can't give comes from the others."""
    today = np.asarray(today, float)
    s = np.clip(today.copy(), lo, hi)
    for _ in range(50):
        left = s.sum() - total
        free = (s > lo + 1e-9) & (today > 0)
        if left <= 1e-6 or not free.any():
            break
        take = left * today[free] / today[free].sum()
        s[free] = np.maximum(s[free] - take, lo[free])
    return s


def limit_reason(k, campaign, value, today, lo_parts, hi_parts, rules, locked):
    """Which guardrail(s) this campaign's recommended spend ran into, in plain words."""
    if rules.get("campaigns", {}).get(campaign, {}).get("lock"):
        return LIMIT_WORDS["user_lock"]
    if campaign in locked:
        return LIMIT_WORDS["locked"]
    near = lambda a, b: abs(a - b) <= max(1.0, 0.002 * b)
    hit = []
    if value > today[k] + 1:
        hit = [name for name, v in hi_parts.items() if near(value, v[k])]
    elif value < today[k] - 1:
        hit = [name for name, v in lo_parts.items() if near(value, v[k])]
    up, down = campaign_limits(rules, campaign)
    words = {"up": round(up * 100), "down": round(down * 100), "share": round(rules["max_share"] * 100),
             "cut": round(100 * (1 - lo_parts["cut"][k] / today[k])) if "cut" in lo_parts and today[k] else 0}
    return "; ".join(LIMIT_WORDS[h].format(**words) for h in hit)


# ---------------------------------------------------------------- the whole step
def next_dollar_ranges(client, target, models, campaigns):
    """{model: (lows, highs)} of each campaign's 90% next-dollar ROI range, from model_results."""
    res = load_table(client, "model_results")
    res = res[res["target"] == target].set_index(["model", "campaign"])
    return {m: (res.loc[[(m, c) for c in campaigns], "mroi_low"].to_numpy(float),
                res.loc[[(m, c) for c in campaigns], "mroi_high"].to_numpy(float)) for m in models}


def setup(client, target=None, voters=None, **overrides):
    """Everything a plan needs, read once from the saved tables: target, guardrails, voting models,
    today's spend, each model's curves and the locked campaigns. overrides: guardrails to use instead
    of the saved ones (the app's own limits; benchmarks)."""
    target, info = choose_target(client, target)
    rules = {**guardrails(client), **overrides}
    models = voters if voters is not None else current_models(client, target, rules["voters"])
    if not models:
        raise UserError("No up-to-date model results to plan with. Run the models first: "
                        "python -m src.refresh")
    spend = spend_today_and_seen(client)
    curves_table = load_table(client, "response_curves")
    curves_table = curves_table[curves_table["target"] == target]
    spend = spend[spend.index.isin(set(curves_table["campaign"]))].sort_index()
    locked = dont_move(client, target) if rules.get("lock_dont_move_yet", True) else set()
    curves = {m: [curve_function(curves_table[(curves_table["model"] == m) & (curves_table["campaign"] == c)])
                  for c in spend.index] for m in models}
    return {"client": client, "target": target, "info": info, "rules": rules, "models": models,
            "spend": spend, "today": spend["today"].to_numpy(float), "curves": curves, "locked": locked}


def impact(ctx, proposed):
    """Each model's expected change in the daily target if spend moves from today's split to `proposed`."""
    proposed = np.asarray(proposed, float)
    return {m: float(sum(f(p) - f(t) for f, p, t in zip(ctx["curves"][m], proposed, ctx["today"])))
            for m in ctx["models"]}


def make_plans(ctx, extra=0.0):
    """{plan name: daily spend per campaign} for each model and the consensus, plus the limits used.
    extra = 0: same total budget; extra = 0.05: 5% more budget, added only; extra = -0.05: a 5% cut, cuts only."""
    rules, spend, today = ctx["rules"], ctx["spend"], ctx["today"]
    lo, hi, lo_parts, hi_parts = limits(spend, rules, ctx["locked"], extra)
    ranges = (next_dollar_ranges(ctx["client"], ctx["target"], ctx["models"], spend.index)
              if rules.get("move_only_when_sure") else None)
    total = today.sum() * (1 + extra)
    start = (spread(today, lo, hi, total) if extra > 0 else cut_spread(today, lo, hi, total) if extra < 0 else today)
    plans = plan(ctx["curves"], start, lo, hi, ranges, base_spend=today)
    return plans, (lo, hi, lo_parts, hi_parts), start


def scenario_name(extra):
    return "same budget" if extra == 0 else f"{extra:+.0%} budget"


def plan_table(ctx, plans, parts, extra=0.0):
    """The plans as budget_plan rows (amounts per day)."""
    _, _, lo_parts, hi_parts = parts
    today, spend, models = ctx["today"], ctx["spend"], ctx["models"]
    rows, version = [], data_version(ctx["client"])
    for name, rec in plans.items():
        judges = models if name == CONSENSUS else [name]
        for k, c in enumerate(spend.index):
            changes = [ctx["curves"][m][k](rec[k]) - ctx["curves"][m][k](today[k]) for m in judges]
            rows.append({
                "model": name, "target": ctx["target"], "scenario": scenario_name(extra), "extra_share": extra,
                "campaign": c, "platform": spend["platform"][c],
                "current_spend": round(today[k], 2), "recommended_spend": round(rec[k], 2),
                "change_share": round(rec[k] / today[k] - 1, 4) if today[k] else 0.0,
                "expected_change": float(np.median(changes)),
                "expected_change_low": min(changes), "expected_change_high": max(changes),
                "guardrail_applied": limit_reason(k, c, rec[k], today, lo_parts, hi_parts, ctx["rules"], ctx["locked"]),
                "period": "per day", "voters": ", ".join(models), "data_version": version,
            })
    return pd.DataFrame(rows)


def run(client, target=None, say=print, voters=None, save=True, extra=0.0, **overrides):
    """Make every model's plan and the consensus plan; save them to budget_plan. Returns the table.
    voters: which models vote (default: the guardrails' list, those with up-to-date results).
    extra: added budget as a share (0.05 = the "where should my next 5% go?" question).
    overrides: guardrails to use instead of the saved ones (benchmarks only), e.g. max_change=0.1."""
    ctx = setup(client, target, voters, **overrides)
    plans, parts, _ = make_plans(ctx, extra)
    table = plan_table(ctx, plans, parts, extra)
    if save:
        save_rows(table, client, "budget_plan", keys=("model", "target", "scenario"))
    _print(table, ctx["models"], ctx["locked"], say)
    return table


def _print(table, models, locked, say):
    say(f"Budget plans (per day; {table['scenario'].iloc[0]}). Models voting: {', '.join(models)}.")
    if locked:
        say(f"Kept as is (don't move money yet): {', '.join(sorted(locked))}.")
    for name, g in table.groupby("model", sort=False):
        moved = g.loc[(g["recommended_spend"] - g["current_spend"]).abs() > 1]
        lo, hi = g["expected_change_low"].sum(), g["expected_change_high"].sum()
        gain = f"{g['expected_change'].sum():+,.0f}" + (f" (models: {lo:+,.0f} to {hi:+,.0f})" if name == CONSENSUS else "")
        say(f"\n{name}: expected change {gain} per day")
        if moved.empty:
            say("  no change recommended")
        for _, r in moved.iterrows():
            note = f"  [{r['guardrail_applied']}]" if r["guardrail_applied"] else ""
            say(f"  {r['campaign']:<20} {r['current_spend']:>8,.0f} -> {r['recommended_spend']:>8,.0f} "
                f"({r['change_share']:+.0%}){note}")


if __name__ == "__main__":
    import sys
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    extra = next((float(a.split("=")[1]) for a in sys.argv if a.startswith("--extra=")), 0.0)
    try:
        run(client_from_command_line(), args[1] if len(args) > 1 else None, extra=extra)
    except UserError as e:
        print(e)
