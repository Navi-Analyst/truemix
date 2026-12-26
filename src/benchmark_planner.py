"""
benchmark_planner.py: grades the budget planner's plans on the demo's TRUE curves (answer key).

Plan and pass marks (written before the first run): docs/benchmarks/2026-12-16-budget-planner-plan.md

  1. Rebuild each campaign's true steady curve from truth.json and the clean spend data:
     daily spend s -> scale * Hill(s / (1 - decay), half, shape), where `half` and `scale` are
     recovered exactly as the generator made them. Check: reproduces true_mroi within 2%.
  2. Score every saved plan (each model's and the consensus) by its TRUE change in daily revenue.
  3. The best possible plan under the truth with the same guardrails, for comparison.

Run:  python -m src.benchmark_planner        (demo only; needs results/budget_plan.csv)
      python -m src.benchmark_planner --careful
        three versions of the consensus plan on the demo and the 22 Heusch datasets
        (plan: docs/benchmarks/2026-12-16-careful-planner-plan.md)
      python -m src.benchmark_planner --extra
        "where should 5% more go?" on the same datasets (plan: docs/benchmarks/2026-12-16-extra-budget-plan.md)
      python -m src.benchmark_planner --cut
        "we have to cut 5% / 10%, where?" (plan: docs/benchmarks/2026-12-23-budget-cut-plan.md)
"""

import json

import numpy as np
import pandas as pd

import src.core.paths as paths
from src.core.paths import client_paths
from src.core.tables import load_table
from src.planning import optimizer

CLIENT = "demo_ecommerce"
MROI_STEP = 0.10


def _adstock(x, decay):
    out = np.zeros_like(x, dtype=float)
    for t in range(len(x)):
        out[t] = x[t] + (out[t - 1] * decay if t > 0 else 0)
    return out


def _hill(x, half, shape):
    return x ** shape / (x ** shape + half ** shape)


def true_curves(client=CLIENT):
    """{campaign: function(daily spend) -> true steady daily revenue}, plus a check table."""
    truth = json.loads((client_paths(client)["data"] / "_truth" / "truth.json").read_text())
    ads = load_table(client, "ads_daily")
    daily = ads.pivot_table(index="date", columns="campaign", values="spend", aggfunc="sum")
    daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max())).fillna(0)
    curves, check = {}, []
    for c in truth["campaigns"]:
        name, decay, shape = c["campaign"], c["adstock_decay"], c["hill_shape"]
        stocked = _adstock(daily[name].to_numpy(float), decay)
        half = c["half_saturation_x_avg"] * stocked.mean()
        scale = c["true_revenue"] / _hill(stocked, half, shape).sum()
        f = (lambda s, scale=scale, decay=decay, half=half, shape=shape:
             float(scale * _hill(s / (1 - decay), half, shape)))
        level = c["mroi_spend_level"]
        mroi = (f(level * (1 + MROI_STEP)) - f(level)) / (level * MROI_STEP)
        curves[name] = f
        check.append({"campaign": name, "true_mroi": c["true_mroi"], "rebuilt": round(mroi, 3),
                      "off_by": round(mroi / c["true_mroi"] - 1, 4)})
    return curves, pd.DataFrame(check)


def run(client=CLIENT, target="revenue"):
    curves, check = true_curves(client)
    print("Rebuilt true curves vs the answer key's next-dollar ROI:")
    print(check.to_string(index=False))
    ok = check["off_by"].abs().max() <= 0.02
    print(f"Within 2% for every campaign: {'yes' if ok else 'NO: grading below is not trustworthy'}\n")

    plans = load_table(client, "budget_plan")
    plans = plans[plans["target"] == target]
    rows = []
    for name, g in plans.groupby("model", sort=False):
        true_gain = sum(curves[r.campaign](r.recommended_spend) - curves[r.campaign](r.current_spend)
                        for r in g.itertuples())
        rows.append({"plan": name, "predicted_gain": g["expected_change"].sum(), "true_gain": true_gain})

    # Best possible plan under the truth, same limits (same spend, guardrails and locks as the saved plans)
    g = plans[plans["model"] == "consensus"].set_index("campaign")
    rules = optimizer.guardrails(client)
    spend = optimizer.spend_today_and_seen(client).loc[g.index]
    locked = optimizer.dont_move(client, target) if rules.get("lock_dont_move_yet", True) else set()
    lo, hi, _, _ = optimizer.limits(spend, rules, locked)
    today = spend["today"].to_numpy(float)
    fs = [curves[c] for c in g.index]
    best = optimizer._search(lambda s: sum(f(x) for f, x in zip(fs, s)), today, lo, hi)
    best_gain = sum(f(b) - f(t) for f, b, t in zip(fs, best, today))
    rows.append({"plan": "best possible (truth)", "predicted_gain": np.nan, "true_gain": best_gain})

    table = pd.DataFrame(rows)
    table["share_of_best"] = table["true_gain"] / best_gain
    print("Daily revenue change from each plan (same total budget):")
    print(table.round(2).to_string(index=False))
    print("\nBest possible split under the truth:")
    print(pd.DataFrame({"today": today.round(0), "best": best.round(0),
                        "change": (best / today - 1).round(2)}, index=g.index).to_string())
    consensus = table.loc[table["plan"] == "consensus", "true_gain"].iloc[0]
    print(f"\nPass mark 1 (consensus doesn't lose money under the truth): "
          f"{'PASSED' if consensus >= 0 else 'NOT PASSED'} ({consensus:+,.0f} per day)")
    return table


# ---------------------------------------------------------------- careful versions (second plan)
VERSIONS = {"as built": {"max_change": 0.30, "move_only_when_sure": False},
            "careful": {"max_change": 0.10, "move_only_when_sure": False},
            "sure": {"max_change": 0.10, "move_only_when_sure": True}}
VOTERS = ["regression", "ridge", "pymc_mmm"]
CAREFUL_SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-16-careful-planner-results.csv"
# Meridian as a fourth voter where its run passed (plan: docs/benchmarks/2026-12-20-meridian-heusch-plan.md, "Afterwards")
MERIDIAN_VOTERS = VOTERS + ["meridian_mmm"]
MERIDIAN_SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-20-meridian-planner-results.csv"


def heusch_curves():
    """{campaign: true steady daily revenue at a daily spend}: the notebook's own curve functions.
    Its carry-over weights add up to 1, so a steady weekly spend w (thousands) gives coefficient x saturation(w)."""
    from src import benchmark_heusch as bh
    nb = bh.notebook_functions()
    curves = {}
    for key, (_, campaign) in bh.CHANNELS.items():
        cfg = nb["CHANNEL_CONFIGS"][key]
        curves[campaign] = (lambda d, cfg=cfg: float(cfg["coefficient"] * nb["logistic_saturation"](
            np.array([7 * d / bh.MONEY]), cfg["saturation_lambda"])[0] * bh.MONEY / 7))
    return curves


def grade(client, curves, voters, locks):
    """True daily gain of each version's consensus plan, and of the best possible split (same limits)."""
    rows = []
    quiet = lambda *_: None
    for version, rules in VERSIONS.items():
        table = optimizer.run(client, "revenue", say=quiet, voters=voters, save=False,
                              lock_dont_move_yet=locks, **rules)
        g = table[table["model"] == "consensus"].set_index("campaign")
        gain = sum(curves[c](r.recommended_spend) - curves[c](r.current_spend) for c, r in g.iterrows())
        spend = optimizer.spend_today_and_seen(client).loc[g.index]
        all_rules = {**optimizer.guardrails(client), **rules}
        locked = optimizer.dont_move(client, "revenue") if locks else set()
        lo, hi, _, _ = optimizer.limits(spend, all_rules, locked)
        today = spend["today"].to_numpy(float)
        fs = [curves[c] for c in g.index]
        best = optimizer._search(lambda s: sum(f(x) for f, x in zip(fs, s)), today, lo, hi)
        best_gain = sum(f(b) - f(t) for f, b, t in zip(fs, best, today))
        moved = int(((g["recommended_spend"] - g["current_spend"]).abs() > 1).sum())
        rows.append({"dataset": client, "version": version, "voters": ", ".join(voters),
                     "campaigns_moved": moved, "predicted_gain": g["expected_change"].sum(),
                     "predicted_low": g["expected_change_low"].sum(), "true_gain": gain,
                     "best_gain": best_gain, "daily_revenue": float(sum(curves[c](t) for c, t in zip(g.index, today)))})
    return rows


def careful(voter_sets=(VOTERS,), summary=CAREFUL_SUMMARY):
    """voter_sets: each list is graded separately (only models whose run passed its checks vote)."""
    from src import benchmark_heusch as bh
    rows = []
    tag = lambda allowed, new: [{**r, "voter_set": "+".join(allowed)} for r in new]
    for allowed in voter_sets:
        rows += tag(allowed, grade(CLIENT, true_curves(CLIENT)[0], allowed, locks=True))
    curves = heusch_curves()
    demo_dir, paths.CLIENTS_DIR = paths.CLIENTS_DIR, bh.ROOT / "clients"
    for version in bh.VERSIONS:
        for how in bh.INPUTS:
            client = bh.client_name(version, how)
            status = json.loads((paths.CLIENTS_DIR / client / "status.json").read_text())
            for allowed in voter_sets:
                voters = [m for m in allowed if m in status and not status[m]["fails"]]
                rows += tag(allowed, grade(client, curves, voters, locks=False))
    paths.CLIENTS_DIR = demo_dir
    table = pd.DataFrame(rows)
    table["true_gain"] = table["true_gain"].where(table["true_gain"].abs() >= 1, 0.0)   # under $1 a day = rounding
    table["share_of_best"] = table["true_gain"] / table["best_gain"]
    table.to_csv(summary, index=False)
    print(table.round(2).to_string(index=False))
    print("\nPer version:")
    for (vset, version), g in table.groupby(["voter_set", "version"], sort=False):
        lost = g[g["true_gain"] < 0]
        if len(voter_sets) > 1:
            print(f"  [{vset}]", end="")
        print(f"  {version:9s} loses money in {len(lost)} of {len(g)} datasets"
              f" ({'PASSED' if lost.empty else 'NOT PASSED'}); moves something in {(g['campaigns_moved'] > 0).sum()};"
              f" median share of best {g['share_of_best'].median():.0%}; worst {g['true_gain'].min():+,.0f}/day")
    return table


# ---------------------------------------------------------------- "next 5%" mode (third plan)
EXTRA = 0.05
EXTRA_SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-16-extra-budget-results.csv"


def grade_extra(client, curves, voters, locks):
    """True extra daily revenue from the suggested split, the proportional spread and the best split."""
    ctx = optimizer.setup(client, "revenue", voters, lock_dont_move_yet=locks)
    plans, (lo, hi, _, _), even = optimizer.make_plans(ctx, EXTRA)
    names = list(ctx["spend"].index)
    fs, today = [curves[c] for c in names], ctx["today"]
    gain = lambda s: sum(f(x) - f(t) for f, x, t in zip(fs, s, today))
    best = optimizer._search(lambda s: sum(f(x) for f, x in zip(fs, s)), even, lo, hi)
    extra_money = today.sum() * EXTRA
    predicted = optimizer.impact(ctx, plans["consensus"])
    return {"dataset": client, "voters": ", ".join(ctx["models"]), "extra_per_day": extra_money,
            "suggested_true": gain(plans["consensus"]), "even_true": gain(even), "best_true": gain(best),
            "suggested_predicted_low": min(predicted.values()), "suggested_predicted_high": max(predicted.values()),
            "moved_from_even": float(np.abs(plans["consensus"] - even).sum() / 2)}


def extra_budget():
    from src import benchmark_heusch as bh
    rows = [grade_extra(CLIENT, true_curves(CLIENT)[0], VOTERS, locks=True)]
    curves = heusch_curves()
    paths.CLIENTS_DIR = bh.ROOT / "clients"
    for version in bh.VERSIONS:
        for how in bh.INPUTS:
            client = bh.client_name(version, how)
            status = json.loads((paths.CLIENTS_DIR / client / "status.json").read_text())
            rows.append(grade_extra(client, curves, [m for m in VOTERS if m in status and not status[m]["fails"]], False))
    table = pd.DataFrame(rows)
    for k in ("suggested", "even", "best"):
        table[f"{k}_per_dollar"] = table[f"{k}_true"] / table["extra_per_day"]
    table["difference"] = table["suggested_true"] - table["even_true"]
    table["passed"] = table["difference"] > -1                       # under $1 a day = equal
    table.to_csv(EXTRA_SUMMARY, index=False)
    print(table[["dataset", "voters", "extra_per_day", "suggested_per_dollar", "even_per_dollar", "best_per_dollar",
                 "difference", "suggested_predicted_low", "suggested_predicted_high", "suggested_true"]].round(2).to_string(index=False))
    lost = (~table["passed"]).sum()
    print(f"\nPass mark (suggested >= even spread in every dataset): {'PASSED' if lost == 0 else 'NOT PASSED'}"
          f" ({lost} of {len(table)} worse); median extra $ per $1: suggested {table['suggested_per_dollar'].median():.2f},"
          f" even {table['even_per_dollar'].median():.2f}, best {table['best_per_dollar'].median():.2f}")
    return table


# ---------------------------------------------------------------- budget cut (plan 2026-12-23)
CUTS = (0.05, 0.10)
CUT_SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-23-budget-cut-results.csv"


def grade_cut(client, curves, voters, locks, cut):
    """True revenue lost by the suggested cut, the even cut and the best possible cut (same limits)."""
    ctx = optimizer.setup(client, "revenue", voters, lock_dont_move_yet=locks)
    plans, (lo, hi, _, _), even = optimizer.make_plans(ctx, -cut)
    names = list(ctx["spend"].index)
    fs, today = [curves[c] for c in names], ctx["today"]
    gain = lambda s: sum(f(x) - f(t) for f, x, t in zip(fs, s, today))
    best = optimizer._search(lambda s: sum(f(x) for f, x in zip(fs, s)), even, lo, hi)
    cut_money = today.sum() - np.asarray(even).sum()
    predicted = optimizer.impact(ctx, plans["consensus"])
    return {"dataset": client, "cut": cut, "voters": ", ".join(ctx["models"]), "cut_per_day": cut_money,
            "suggested_true": gain(plans["consensus"]), "even_true": gain(even), "best_true": gain(best),
            "suggested_predicted_low": min(predicted.values()), "suggested_predicted_high": max(predicted.values()),
            "moved_from_even": float(np.abs(plans["consensus"] - even).sum() / 2)}


def budget_cut():
    from src import benchmark_heusch as bh
    demo_curves = true_curves(CLIENT)[0]
    curves = heusch_curves()
    heusch = []
    old_dir = paths.CLIENTS_DIR
    rows = [grade_cut(CLIENT, demo_curves, VOTERS, True, cut) for cut in CUTS]
    paths.CLIENTS_DIR = bh.ROOT / "clients"
    try:
        for version in bh.VERSIONS:
            for how in bh.INPUTS:
                client = bh.client_name(version, how)
                status = json.loads((paths.CLIENTS_DIR / client / "status.json").read_text())
                voters = [m for m in VOTERS if m in status and not status[m]["fails"]]
                for cut in CUTS:
                    heusch.append(grade_cut(client, curves, voters, False, cut))
    finally:
        paths.CLIENTS_DIR = old_dir
    table = pd.DataFrame(rows + heusch)
    for k in ("suggested", "even", "best"):
        table[f"{k}_lost_per_dollar"] = -table[f"{k}_true"] / table["cut_per_day"]
    table["difference"] = table["suggested_true"] - table["even_true"]
    table["passed"] = table["difference"] > -1                       # under $1 a day = equal
    table.to_csv(CUT_SUMMARY, index=False)
    print(table[["dataset", "cut", "voters", "cut_per_day", "suggested_lost_per_dollar", "even_lost_per_dollar",
                 "best_lost_per_dollar", "difference", "suggested_predicted_low", "suggested_predicted_high",
                 "suggested_true"]].round(2).to_string(index=False))
    for cut in CUTS:
        t = table[table["cut"] == cut]
        print(f"cut {cut:.0%}: suggested worse than even in {(~t['passed']).sum()} of {len(t)}; median revenue lost "
              f"per $1 cut: suggested {t['suggested_lost_per_dollar'].median():.2f}, even "
              f"{t['even_lost_per_dollar'].median():.2f}, best {t['best_lost_per_dollar'].median():.2f}")
    lost = (~table["passed"]).sum()
    print(f"\nPass mark (suggested loses no more than the even cut, every dataset, 5% and 10%): "
          f"{'PASSED' if lost == 0 else 'NOT PASSED'} ({lost} of {len(table)} worse)")
    return table


if __name__ == "__main__":
    import sys
    if "--careful" in sys.argv and "--meridian" in sys.argv:
        careful((VOTERS, MERIDIAN_VOTERS), MERIDIAN_SUMMARY)
    elif "--careful" in sys.argv:
        careful()
    elif "--extra" in sys.argv:
        extra_budget()
    elif "--cut" in sys.argv:
        budget_cut()
    else:
        run()
