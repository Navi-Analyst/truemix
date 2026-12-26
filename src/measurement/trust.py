"""
trust.py: the "Can we trust this?" check. Roadmap 3e.
  step 1 (stage "data"): data only, before any model runs. Rules: docs/benchmarks/2026-12-15-trust-check-plan.md.
  step 2 (stage "after_models"): what the saved models produced. Rules: docs/benchmarks/2026-12-15-trust-check-step2-plan.md.

Gives each channel a light (green / amber / red) with a plain reason, plus lights for the business as a whole.
Nothing is fixed or ignored: the lights travel with the results as warnings, with a suggestion of what would help.
Rules and limits (set before running it on any data): docs/benchmarks/2026-12-15-trust-check-plan.md.
Every check uses full Monday-Sunday weeks in the modelling window (the weeks Model 3 uses).

Run from the project folder:  python -m src.measurement.trust [client] [target] [--what-if]
Writes results/trust_check.csv (every check) and results/trust_actions.csv (the top 3).
--what-if (step 4a, a few minutes): estimates how much the suggested lift test could narrow that channel's ROI range,
  with Model 3 (docs/benchmarks/2026-12-15-what-if-lift-test-plan.md) -> results/trust_whatif.csv.
  Only this option loads PyMC; the app never does.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd


from src.core.errors import UserError
from src.core.tables import load_table, save_rows, save_table
from src.core.models import CHECK_RUNS, check_runs_among  # noqa: F401  (CHECK_RUNS kept importable here)
from src.measurement.prepare import build_inputs, to_weekly

ORDER = {"green": 0, "amber": 1, "red": 2}
SALE_WEEK_ABOVE_USUAL = 0.05     # a sale week's average discount is at least 5 points above the median week

# Limits from the plan. (amber, red); None = no red level. "below": a value UNDER the limit is a problem.
LIMITS = {
    "size": dict(amber=0.03, red=None, below=True),
    "spend_variation": dict(amber=0.30, red=0.15, below=True),
    "weeks_with_spend": dict(amber=26, red=None, below=True),
    "moves_with_another_channel": dict(amber=0.80, red=0.90, below=False),
    "follows_sales": dict(amber=0.90, red=None, below=False),
    "sale_week_push": dict(amber=1.5, red=None, below=False),
    "history": dict(amber=78, red=52, below=True),
    "sales_noise": dict(amber=0.10, red=None, below=False),          # red removed 2026-12-15 (see the step 2 plan)
    "ads_vs_sales": dict(amber=0.05, red=None, below=True),
    "data_taught_little": dict(amber=0.7, red=None, below=False),    # red removed 2026-12-15 (see the step 2 plan)
}
# Runs kept only as a check, never as a voter (the same three models as the app and the planner):
# PyMC-Marketing without its lift test shows the test's effect. Left out only when the calibrated run is there;
# on data without lift tests (e.g. the outside benchmarks) the uncalibrated run IS Model 3 and still counts.
# Meridian without its lift test likewise (2026-12-20). Each twin is left out only when ITS calibrated run is there.
# The rule itself lives in src/core/models.py (shared with the explanations).


def check_runs(client, target):
    """The check-only runs to leave out of the advice and warnings for this client and target (2026-12-17)."""
    from src.core.tables import data_version
    try:
        fit = load_table(client, "model_fit")
    except FileNotFoundError:
        return ()
    fit = fit[(fit["target"] == target) & (fit["data_version"].astype(str) == data_version(client))]
    return check_runs_among(fit["model"])


JUMP_MIN, JUMP_TIMES_TYPICAL = 0.15, 4       # an unexplained week: every model misses by > 15% and > 4x its typical miss
MODEL_NAMES = {"Model 1": ("regression",), "Model 2": ("ridge",), "Model 3": ("pymc_mmm", "pymc_mmm_uncalibrated",
                                                                         "pymc_mmm_uncalibrated_long")}
# Model 4 (Meridian) is left out on purpose: it is optional (it needs its own environment), so a client
# without it isn't told that a model "gave no answer". When its results are current, it still counts in the advice.


def _light(check, value):
    if value is None or pd.isna(value):
        return "green"
    lim = LIMITS[check]
    bad = (lambda limit: value < limit) if lim["below"] else (lambda limit: value >= limit)
    if lim["red"] is not None and bad(lim["red"]):
        return "red"
    return "amber" if bad(lim["amber"]) else "green"


def _row(level, campaign, check, value, reason, suggestion, status=None, stage="data"):
    status = status or _light(check, value)
    lim = LIMITS.get(check, {})
    limit = "" if not lim else f"{'under' if lim['below'] else 'over'} {lim['amber']}" + (f" / {lim['red']}" if lim["red"] else "")
    return {"stage": stage, "level": level, "campaign": campaign, "check": check, "status": status,
            "value": None if value is None else round(float(value), 3), "limit": limit,
            "reason": reason if status != "green" else "", "suggestion": suggestion if status != "green" else ""}


def check(client, target=None):
    """All data-only checks for one client and target. Returns one row per check (contract "trust_check")."""
    inputs = to_weekly(build_inputs(client, target))
    spend, y, controls = inputs["spend"], inputs["y"], inputs["controls"]
    spend = spend.loc[:, spend.sum() > 0]
    rows = []

    # --- Channel checks ---
    total = spend.sum().sum()
    corr = spend.corr()
    promo_weeks = None
    if "promotion_discount" in controls:            # a sale week: discount clearly above the brand's usual week
        discount = controls["promotion_discount"]   # (2026-12-15 fix: "above 0" misfired on daily average discounts)
        promo_weeks = discount >= discount.median() + SALE_WEEK_ABOVE_USUAL
    for c in spend.columns:
        s = spend[c]
        share = s.sum() / total
        rows.append(_row("channel", c, "size", share,
                         f"{share:.1%} of ad spend: its effect is hard to see among normal ups and downs.",
                         "Group it with a similar channel, or read its result as a rough guide only."))
        cv = s.std() / s.mean()
        rows.append(_row("channel", c, "spend_variation", cv,
                         f"Weekly spend changes little (it varies by {cv:.0%} of its average), so the data struggle to show what each dollar does.",
                         "Run a budget test: raise or cut this channel by about 30% for 4-6 weeks."))
        active = int((s > 0).sum())
        rows.append(_row("channel", c, "weeks_with_spend", active,
                         f"Only {active} weeks with spend.", "Wait for more weeks of data, or group it with a similar channel."))
        others = corr[c].drop(c).dropna()
        if len(others):
            partner, r = others.idxmax(), others.max()
            rows.append({**_row("channel", c, "moves_with_another_channel", r,
                                f"Its spend moves almost in step with {partner} (correlation {r:.2f}), so the models can't tell their effects apart.",
                                f"Group it with {partner}, or change one of the two budgets on its own for a few weeks."),
                         "related": partner})
        r = np.corrcoef(s, y)[0, 1]
        rows.append(_row("channel", c, "follows_sales", r,
                         f"Its spend rises and falls with sales (correlation {r:.2f}). Budgets may be following sales rather than causing them.",
                         "A lift test would show how much of the sales the ads really cause."))
        if promo_weeks is not None and promo_weeks.any() and (~promo_weeks).any():
            push = s[promo_weeks].mean() / max(s[~promo_weeks].mean(), 1e-9)
            rows.append(_row("channel", c, "sale_week_push", push,
                             f"Spend is {push:.1f}x higher in sale weeks, so its result depends on the promotions file being complete.",
                             "Check that every sale, discount and price change is in the promotions file."))

    # --- Business checks ---
    weeks = len(y)
    rows.append(_row("business", "", "history", weeks, f"Only {weeks} full weeks of data: results can shift as more data arrives.",
                     "Use at least 18 months of history if you have it."))
    noise = float((y / y.rolling(5, center=True, min_periods=3).median() - 1).abs().median())
    rows.append(_row("business", "", "sales_noise", noise,
                     f"Weekly sales jump around a lot (typically {noise:.0%} from the weeks around them), which hides the ads' effect.",
                     "Add anything that explains the jumps (promotions, stock-outs, launches), or rely more on lift tests."))
    ratio = total / y.sum()
    rows.append(_row("business", "", "ads_vs_sales", ratio,
                     f"Ad spend is only {ratio:.1%} of sales, so the ads' effect is small next to everything else.",
                     "Read the results as rough guides; a lift test on the biggest channel would help most."))
    rows.append(_row("business", "", "promotions", None, "No promotions file: sales jumps from sales events may be credited to ads.",
                     "Upload your promotions or discount calendar (even a rough one).",
                     status="green" if "promotion_discount" in controls else "amber"))
    try:
        tests = load_table(client, "lift_tests")
        has_tests = bool((tests["target"] == inputs["target"]).any())
    except FileNotFoundError:
        has_tests = False
    rows.append(_row("business", "", "lift_tests", None, "No lift tests: every return per $1 rests on the data and the models' assumptions alone.",
                     "Add any lift or geo tests you've run, including disappointing ones.",
                     status="green" if has_tests else "amber"))

    table = pd.DataFrame(rows)
    table.insert(0, "target", inputs["target"])
    return table


def _simple_average_error(inputs):
    """Hidden-weeks error of a forecast that just repeats the average of the 13 weeks before them."""
    y = inputs["y"]
    hidden, before = y.iloc[-12:], y.iloc[-25:-12]
    return float((abs(before.mean() - hidden) / hidden).mean())


def _unexplained_weeks(client, target, models):
    """Training weeks where EVERY model misses in the same direction by more than 15% and more than 4x
    its own typical weekly miss. Returns a list of (week start, average miss as a share of the prediction)."""
    p = load_table(client, "model_predictions")
    p = p[(p["target"] == target) & p["model"].isin(models) & ~p["is_holdout"].astype(bool)].copy()
    p["week"] = p["date"].dt.to_period("W").dt.start_time
    flags = []
    for model, g in p.groupby("model"):
        w = g.groupby("week").agg(actual=("actual", "sum"), predicted=("predicted", "sum"), days=("date", "nunique"))
        if w["days"].max() > 1:                         # daily model: full weeks only
            w = w[w["days"] == 7]
        miss = w["actual"] / w["predicted"] - 1
        limit = max(JUMP_MIN, JUMP_TIMES_TYPICAL * miss.abs().median())
        flags.append(miss.where(miss.abs() > limit))
    if not flags:
        return []
    table = pd.concat(flags, axis=1).dropna()           # weeks every model flags
    same_way = table.gt(0).all(axis=1) | table.lt(0).all(axis=1)
    return [(week, float(row.mean())) for week, row in table[same_way].iterrows()]


def after_models(client, target=None, skip=()):
    """Step 2: checks on what the models produced (current data only, the results `compare` uses).
    `skip`: models to leave out (benchmark folders keep runs that failed the convergence rules)."""
    from src.measurement.compare import compare
    from src.core.profiles import choose_target
    target = choose_target(client, target)[0]
    skip = tuple(skip) + check_runs(client, target)
    target, models, results, fit, comparison, _ = compare(client, target, skip=skip, save=False)
    rows = []
    row = lambda *a, **k: rows.append(_row(*a, stage="after_models", **k))

    # --- Channel checks ---
    m3 = next((m for m in MODEL_NAMES["Model 3"] if m in models), None)
    if m3 and "posterior_to_prior_width" in results:
        widths = results[results["model"] == m3].set_index("campaign")["posterior_to_prior_width"]
        for c, w in widths.dropna().items():
            row("channel", c, "data_taught_little", w,
                f"The data told the model little about this channel, so its answer is mostly an assumption "
                f"(its range is {w:.0%} as wide as the starting assumption's).",
                "A lift test on this channel would replace the assumption with evidence.")
    for _, r in comparison.iterrows():
        if r["models"] > 1:
            status = {"disagree": "red", "partly": "amber"}.get(r["agreement"], "green")
            row("channel", r["campaign"], "models_disagree", None,
                f"The models give different answers: each extra $1 brings back ${r['mroi_min']:.2f} to ${r['mroi_max']:.2f}"
                + (", and they clearly disagree." if status == "red" else "."),
                ("Don't move money on this channel until a lift test settles it." if status == "red" else
                 "A lift test would show which model is closer."), status=status)
        row("channel", r["campaign"], "wide_ranges", None,
            "The models are unsure about this channel: the true return could be much higher or lower than their estimate.",
            "Treat its return per $1 as a rough guide.", status="amber" if r["evidence"] == "weak" else "green")

    # --- Business checks ---
    missing = [name for name, names in MODEL_NAMES.items() if not set(names) & set(models)]
    row("business", "", "models_missing", len(missing),
        f"{', '.join(missing)} gave no answer on this data (refused, or not run yet), so fewer models can be compared.",
        "If a model refused, its message says why; a refusal usually means the data can't separate the channels.",
        status="amber" if missing else "green")
    inputs = to_weekly(build_inputs(client, target))
    simple = _simple_average_error(inputs)
    model_error = float(fit["holdout_weekly_mape"].median())
    row("business", "", "better_than_simple_average", model_error,
        f"On the hidden weeks the models miss by {model_error:.0%}, no better than simply repeating the recent average ({simple:.0%}).",
        "The models may not capture what drives your sales: check for missing promotions, events or channels.",
        status="amber" if not model_error < simple else "green")
    weeks = _unexplained_weeks(client, target, models)
    listed = "; ".join(f"week of {w:%Y-%m-%d}: sales {abs(m):.0%} {'above' if m > 0 else 'below'} what the models expect"
                       for w, m in weeks[:5]) + ("; ..." if len(weeks) > 5 else "")
    row("business", "", "unexplained_weeks", len(weeks),
        f"{len(weeks)} week(s) no model explains ({listed}).",
        "Was there a sale, stock-out, launch, outage or tracking problem? Adding it to your files helps every model.",
        status="amber" if weeks else "green")                        # red removed 2026-12-15 (see the step 2 plan)
    table = pd.DataFrame(rows)
    table.insert(0, "target", target)
    table.attrs["unexplained_weeks"] = pd.DataFrame([{"target": target, "week": w, "miss": m} for w, m in weeks],
                                                    columns=["target", "week", "miss"])
    return table


def _save_unexplained(client, target, weeks):
    """Replace this target's unexplained weeks (none = its old rows go too; save_rows would keep them)."""
    try:
        old = load_table(client, "unexplained_weeks")
        old = old[old["target"] != target]
    except FileNotFoundError:
        old = weeks.iloc[:0]
    save_table(pd.concat([old, weeks], ignore_index=True) if len(old) else weeks, client, "unexplained_weeks")


def what_would_help(table, top=3):
    """The top actions (rules and scores: "Top-3" in docs/benchmarks/2026-12-15-trust-check-step2-plan.md).
    Returns rank, action, channel, why (contract "trust_actions"); at most one action of each kind."""
    t = table.copy()
    share = t[t["check"] == "size"].set_index("campaign")["value"].to_dict()
    flagged = lambda check: t[(t["check"] == check) & (t["status"] != "green")]
    status = lambda check: (flagged(check)["status"].iloc[0] if len(flagged(check)) else "green")
    found = []                                                     # (score, kind, action, channel, why)

    if status("promotions") != "green":
        found.append((0.95, "promotions", "Upload your promotions or discount calendar (even a rough one).", "",
                      "Without it, sales jumps from sales events can be credited to ads."))
    weeks = flagged("unexplained_weeks")
    if len(weeks):
        found.append((0.90, "unexplained_weeks", "Check the weeks no model explains, and add what happened to your files.", "",
                      weeks["reason"].iloc[0]))
    uncertain = t[t["check"].isin(["models_disagree", "data_taught_little", "wide_ranges"]) & (t["status"] != "green")]
    if len(uncertain):
        by_channel = uncertain.groupby("campaign")["status"].apply(lambda s: "red" if (s == "red").any() else "amber")
        scores = {c: min(0.99, 0.5 + share.get(c, 0) + (0.3 if st == "red" else 0)) for c, st in by_channel.items()}
        c = max(scores, key=scores.get)
        reasons = " ".join(uncertain[uncertain["campaign"] == c]["reason"])
        first = " your first" if status("lift_tests") != "green" else " a"
        found.append((scores[c], "lift_test", f"Run{first} lift test on {c} ({share.get(c, 0):.0%} of ad spend).", c, reasons))
    twins = flagged("moves_with_another_channel")
    twins = twins[twins["status"] == "red"]
    if len(twins):
        r = twins.assign(pair=twins["campaign"].map(share).fillna(0) + twins["related"].map(share).fillna(0)).sort_values("pair").iloc[-1]
        found.append((0.5 + r["pair"], "twins", r["suggestion"], r["campaign"], r["reason"]))
    steady = flagged("spend_variation")
    steady = steady[steady["campaign"].map(share).fillna(0) >= 0.10]
    if len(steady):
        r = steady.assign(sh=steady["campaign"].map(share)).sort_values("sh").iloc[-1]
        found.append((0.4 + r["sh"], "budget_test", f"Run a budget test on {r['campaign']}: raise or cut it by about 30% for 4-6 weeks.",
                      r["campaign"], r["reason"]))
    push = flagged("sale_week_push")
    push = push[push["campaign"].map(share).fillna(0) >= 0.10]
    if len(push):
        found.append((0.35, "promotions_complete", "Check that every sale, discount and price change is in the promotions file.",
                      push["campaign"].iloc[0], push["reason"].iloc[0]))
    if status("history") != "green":
        found.append((0.30, "history", "Add more history if you have it (at least 18 months).", "", flagged("history")["reason"].iloc[0]))

    found.sort(key=lambda f: -f[0])
    rows = [{"rank": i + 1, "action": a, "channel": c, "why": w, "kind": k, "score": round(sc, 2)}
            for i, (sc, k, a, c, w) in enumerate(found[:top])]
    out = pd.DataFrame(rows, columns=["rank", "action", "channel", "why", "kind", "score"])
    out.insert(0, "target", t["target"].iloc[0])
    return out


MOVES = 0.20          # a channel "moves" if its average ROI changes by more than 20% (step 4b plan)


def what_if_unexplained_weeks(client, target, weeks, skip=()):
    """Step 4b: re-run the models with each unexplained week as a one-off event, on a TEMPORARY copy of the client
    (the real folder is never changed), and compare each channel's average ROI with the saved results.
    weeks: week start dates. Returns rows for the trust_whatif table (action "unexplained_weeks")."""
    import shutil, tempfile
    import src.core.paths as paths
    from src.core.paths import client_paths
    from src.core.profiles import model3_run
    from src.measurement import regression, ridge
    from src.measurement.compare import compare

    target, models, before, *_ = compare(client, target, skip=skip)
    root = client_paths(client)["root"]
    events = pd.DataFrame([{"date": d, "event_type": "one_off", "name": f"week_{w:%Y%m%d}", "value": 1}
                           for w in weeks for d in pd.date_range(w, periods=7)])
    temp, original = Path(tempfile.mkdtemp()), paths.CLIENTS_DIR
    after = []
    try:
        shutil.copytree(root / "standard", temp / client / "standard")
        for f in ["settings.json"]:
            if (root / f).exists():
                shutil.copy(root / f, temp / client / f)
        (temp / client / "results").mkdir()
        paths.CLIENTS_DIR = temp
        try:
            old = load_table(client, "marketing_events")
        except FileNotFoundError:
            old = pd.DataFrame(columns=events.columns)
        save_table(pd.concat([old, events], ignore_index=True), client, "marketing_events")
        for m in models:
            try:
                if m in ("regression", "ridge"):
                    r = (regression if m == "regression" else ridge).fit(client, target)[1]
                    after.append(r.assign(model=m, reliable=True))
                elif m.startswith("pymc_mmm"):
                    from src.measurement import pymc_mmm                  # PyMC only here, on request
                    run = "long" if m.endswith("_long") or model3_run(client) == "long" else "full"
                    model, _, fails = pymc_mmm.run_with_rules(client, target, run, calibrated=m == "pymc_mmm")
                    after.append(pymc_mmm.results_tables(model)[0].assign(model=m, reliable=not fails))
            except UserError:
                continue                                                  # the model refused on the changed data
    finally:
        paths.CLIENTS_DIR = original
        shutil.rmtree(temp, ignore_errors=True)
    after = pd.concat(after, ignore_index=True) if after else pd.DataFrame(columns=["model", "campaign"])
    joined = before.merge(after, on=["model", "campaign"], suffixes=("_before", "_after"))
    listed = ", ".join(f"{w:%Y-%m-%d}" for w in weeks)
    return pd.DataFrame([{"target": target, "action": "unexplained_weeks", "channel": r["campaign"], "model": r["model"],
                          "measure": "average ROI", "before_mid": r["roi_before"], "before_low": r["roi_low_before"],
                          "before_high": r["roi_high_before"], "after_mid": r["roi_after"], "after_low": r["roi_low_after"],
                          "after_high": r["roi_high_after"], "reliable": bool(r["reliable"]),
                          "assumption": f"the weeks of {listed} treated as one-off events"} for _, r in joined.iterrows()])


def weeks_sentence(w, names=None):
    """Plain sentence for step 4b: which channels' returns per $1 depend on the unexplained weeks.
    names: {model code: name for people} (the app passes its friendly names)."""
    names = names or {}
    w = w[w["reliable"]]
    if w.empty:
        return "Couldn't estimate this (the models gave no reliable answer on the changed data)."
    change = (w["after_mid"] / w["before_mid"] - 1)
    moved = w[change.abs() > MOVES]
    if moved.empty:
        return (f"No channel's return per $1 moves more than {MOVES:.0%} if those weeks were one-off events: "
                "they don't change the answer much.")
    named = "; ".join(f"{r['channel']} ${r['before_mid']:.2f} → ${r['after_mid']:.2f} ({names.get(r['model'], r['model'])})"
                      for _, r in moved.iterrows())
    return (f"If those weeks were one-off events (a sale, stock-out, launch or tracking problem), these returns per $1 "
            f"would move by more than {MOVES:.0%}: {named}. Finding out what happened is worth it.")


WHAT_IF_MEASURE = {"average ROI": "return per $1", "next-dollar ROI": "next $1"}


def what_if_sentence(w):
    """The lift-test "what if" in plain words (the reliability caveat is separate: what_if_caveat)."""
    rng = lambda r, when: f"${r[when + '_low']:.2f}–${r[when + '_high']:.2f}"
    width = lambda r, when: r[when + "_high"] - r[when + "_low"]
    parts = []
    for _, r in w.iterrows():
        measure = WHAT_IF_MEASURE.get(r["measure"], r["measure"])
        if width(r, "after") < 0.9 * width(r, "before"):
            parts.append(f"narrow PyMC-Marketing's range for its {measure} from {rng(r, 'before')} to about {rng(r, 'after')}")
        elif measure == "next $1":
            parts.append("say little about the next $1 (a budget test answers that)")
        else:
            parts.append(f"barely narrow PyMC-Marketing's range for its {measure} ({rng(r, 'before')})")
    return (f"A typical 4-week holdout test on {w['channel'].iloc[0]} would likely {' and '.join(parts)}. "
            "It narrows the range; only the real test shows where the answer lands.")


def what_if_caveat(w):
    """'' when every run behind the estimate passed its checks, else a short plain caveat."""
    return ("" if w["reliable"].all() else
            "A rough estimate: one of the PyMC-Marketing runs behind it didn't pass all its sampler checks.")


ADVICE = {   # verdict -> headline for a channel manager (rules: CLAUDE.md "Who uses TrueMix", 2026-12-15)
    "grow": "Room to grow: try up to +10%",
    "trim": "Consider trimming up to 10%",
    "keep": "Keep as is for now",
    "wait": "Don't move money yet",
    "paused": "Paused: no advice",
}


def channel_advice(table, comparison, actions):
    """One plain answer per channel for the channel manager, from the trust check and `compare`'s labels.
    grow / trim: every model's next-dollar range is above / below break-even (the next-dollar ROI is measured on a
    +10% change, so the advice never goes beyond 10%); wait: a red light; keep: anything in between.
    Break-even = $1 / the profit margin (compare's break_even column); $1 when no margin is set."""
    lights = channel_lights(table).set_index("campaign")
    share = table[table["check"] == "size"].set_index("campaign")["value"]
    acted = {}                         # what would settle the NEXT dollar: a budget test first, else a lift test
    for kind in ("lift_test", "budget_test"):
        acted.update(actions[actions["kind"] == kind].set_index("channel")["action"].to_dict() if len(actions) else {})
    is_revenue = table["target"].iloc[0] == "revenue"
    be = float(comparison["break_even"].iloc[0]) if "break_even" in comparison and len(comparison) else 1.0
    line = f"${be:.2f}" + (" (your break-even)" if abs(be - 1) > 1e-9 else "")
    rows = []
    for _, c in comparison.iterrows():
        name = c["campaign"]
        light = lights["light"].get(name, "green")
        mrois = [c[k] for k in c.index if k.endswith("_mroi") and pd.notna(c[k])]
        mid = float(np.median(mrois)) if mrois else np.nan
        if c["agreement"] == "paused":
            verdict, why = "paused", "No spend in the last 13 weeks."
        elif light == "red":
            verdict, why = "wait", lights["why"].get(name, "")
        elif is_revenue and c["pays_back"] == "yes":
            verdict, why = "grow", f"Each extra $1 brings back about ${mid:.2f} (the middle of the models' answers), and every model is sure it's more than {line}."
        elif is_revenue and c["pays_back"] == "no":
            verdict, why = "trim", f"Each extra $1 brings back about ${mid:.2f} (the middle of the models' answers), and every model is sure it's less than {line}."
        else:
            verdict = "keep"
            why = (f"Each extra $1 brings back about ${mid:.2f} (the middle of the models' answers), but the models can't say whether that's above or below "
                   f"{line}." if is_revenue
                   else "The models can't yet say whether more spend would pay off.")
        if verdict in ("keep", "wait") and name in acted:
            why += f" What would settle it: {acted[name][0].lower() + acted[name][1:]}"
        rows.append({"target": table["target"].iloc[0], "campaign": name, "platform": c["platform"], "verdict": verdict,
                     "headline": ADVICE[verdict], "why": why, "next_dollar": mid, "spend_share": share.get(name, np.nan),
                     "light": light})
    order = {"wait": 0, "grow": 1, "trim": 2, "keep": 3, "paused": 4}
    out = pd.DataFrame(rows)
    return out.sort_values(["verdict", "spend_share"], key=lambda col: col.map(order) if col.name == "verdict" else -col)


def channel_lights(table):
    """One light per channel: the worst of its own checks, with the reasons that set it."""
    ch = table[table["level"] == "channel"].copy()
    ch["rank"] = ch["status"].map(ORDER)
    out = []
    for c, g in ch.groupby("campaign"):
        worst = g["rank"].max()
        out.append({"campaign": c, "light": g.loc[g["rank"].idxmax(), "status"],
                    "why": " ".join(g.loc[g["rank"] == worst, "reason"]) if worst else ""})
    return pd.DataFrame(out)


def run(client, target=None, what_if=False, say=print):
    """The whole trust check: data checks, checks after the models (if current results exist), the top 3,
    the channel advice and (what_if=True, a few minutes, needs PyMC) the "what if" estimates. Saves every table.
    Returns a dict of the tables. `say`: where messages go (print, or a quiet function)."""
    import contextlib, io
    from src.core.tables import data_version
    table = check(client, target)
    target = table["target"][0]
    try:
        from src.measurement.compare import compare
        compare(client, target)          # keeps the saved comparison (every run, today's break-even) up to date
        after = after_models(client, target)
        table = pd.concat([table, after], ignore_index=True)
        # Data Ops asks about these weeks ("was this a promotion?", data_ops/promotions.py)
        _save_unexplained(client, target, after.attrs["unexplained_weeks"])
        note = "data and model results"
    except (FileNotFoundError, UserError):
        note = "data only (no model results for the current data yet)"
    save_table(table, client, "trust_check")
    actions = what_would_help(table)
    save_table(actions, client, "trust_actions")
    out = {"table": table, "actions": actions, "advice": None, "whatif": None, "weeks_whatif": None}
    say(f"\nCan we trust this? {client} (target: {target}; checked: {note})\n")
    say("Business:")
    for _, r in table[table["level"] == "business"].iterrows():
        say(f"  {r['status']:5s}  {r['check']:27s} {r['reason']}")
    say("\nChannels:")
    for _, r in channel_lights(table).iterrows():
        say(f"  {r['light']:5s}  {r['campaign']:20s} {r['why']}")
    version = data_version(client)
    if what_if and (actions["kind"] == "lift_test").any():
        from src.measurement.pymc_mmm import what_if_lift_test           # PyMC only here, on request
        channel = actions.loc[actions["kind"] == "lift_test", "channel"].iloc[0]
        say(f"\nWhat if: estimating a lift test on {channel} (two Model 3 runs, a few minutes)...")
        try:
            models = set(load_table(client, "model_fit")["model"])
        except FileNotFoundError:
            models = set()
        with contextlib.redirect_stdout(io.StringIO()):
            out["whatif"] = what_if_lift_test(client, target, channel, calibrated="pymc_mmm" in models)
        save_rows(out["whatif"].assign(data_version=version), client, "trust_whatif", keys=("target", "action"))
    if what_if and (actions["kind"] == "unexplained_weeks").any():
        from src.measurement.compare import compare
        _, models, *_ = compare(client, target)
        weeks = [w for w, _ in _unexplained_weeks(client, target, models)]
        say(f"What if: re-running the models with the {len(weeks)} unexplained week(s) as one-off events...")
        with contextlib.redirect_stdout(io.StringIO()):
            out["weeks_whatif"] = what_if_unexplained_weeks(client, target, weeks)
        save_rows(out["weeks_whatif"].assign(data_version=version), client, "trust_whatif", keys=("target", "action"))
    if (table["stage"] == "after_models").any():
        from src.measurement.compare import compare
        out["advice"] = channel_advice(table, compare(client, target, skip=check_runs(client, target), save=False)[4],
                                       actions)
        save_table(out["advice"], client, "channel_advice")
        say("\nWhat to do with each channel:")
        for _, a in out["advice"].iterrows():
            say(f"  {a['campaign']:20s} {a['headline']:30s} {a['why']}")
    say("\nWhat would help most:" + ("" if len(actions) else " nothing urgent."))
    for _, a in actions.iterrows():
        say(f"  {a['rank']}. {a['action']}\n     Why: {a['why']}")
        if out["whatif"] is not None and a["kind"] == "lift_test":
            say(f"     What if: {what_if_sentence(out['whatif'])} {what_if_caveat(out['whatif'])}".rstrip())
        if out["weeks_whatif"] is not None and a["kind"] == "unexplained_weeks":
            say(f"     What if: {weeks_sentence(out['weeks_whatif'])}")
    say("\nSaved: results/trust_check.csv (every check) and results/trust_actions.csv (the top 3)")
    return out


if __name__ == "__main__":
    from src.core.paths import client_from_command_line
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    run(client_from_command_line(), args[1] if len(args) > 1 else None, what_if="--what-if" in sys.argv)
