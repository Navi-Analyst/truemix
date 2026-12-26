"""
explain.py: plain-English explanations built from TrueMix's saved results (AI Copilot module, roadmap step 7;
design docs/designs/2026-12-20-ai-explanations-design.md; owner's choice: option A, templates only, for now).

Two layers:
  1. FACTS: channel_facts() gathers the numbers for one question from the saved tables only (read-only), each one
     already rounded and written the way it will appear. No AI, fully tested.
  2. WRITER: why_advice() fills fixed sentences with those facts. A later AI writer (option B) would read the same
     facts sheet; check_numbers() makes sure no writer ever shows a number that isn't in the facts.

Rules (each has a test): only the facts sheet is used; never contradicts the advice on What to do; always says how
sure we are and what would settle it; no "ROI" or "Model N" in the channel manager's text; changes nothing.

Run from the project folder:  python -m src.copilot.explain [client] [campaign]
"""

import re
import sys

import pandas as pd

from src.app import style
from src.core.models import counted
from src.core.profiles import break_even, choose_target
from src.core.tables import data_version, load_table

DAYS_PER_MONTH = 365.25 / 12
LIGHT_WORDS = {"green": "The checks found nothing worrying about this channel.",
               "amber": "The checks raise some doubts:",
               "red": "The checks say not to move money here until this is resolved:"}
TEST_NAMES = {"holdout": "a holdout test", "budget_test": "a budget test", "measure_move": "measuring the advised move"}
SETTLES = {"average": "what the channel earns overall", "next-dollar": "what the next $1 brings back"}


def _per_dollar(v):
    """$0.70; a value that rounds to zero is $0.00 (never "$-0.00"); a negative one is −$0.20."""
    v = float(v)
    return f"−${abs(v):.2f}" if v <= -0.005 else f"${max(v, 0):.2f}"


def _day(d):
    d = pd.Timestamp(d)
    return f"{d.day} {d:%b %Y}"


def _owner(name):
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _optional(client, name):
    try:
        return load_table(client, name)
    except FileNotFoundError:
        return pd.DataFrame()


def _counted_models(client, target):
    """Models with results on the current data that count (check-only runs left out; core.models)."""
    fit = _optional(client, "model_fit")
    if fit.empty:
        return [], fit
    fit = fit[(fit["target"] == target) & (fit["data_version"].astype(str) == data_version(client))]
    return counted(list(dict.fromkeys(fit["model"]))), fit


def channel_facts(client, campaign, target=None):
    """The facts sheet for 'why this advice?' on one channel: a dict of plain values, every number already
    written as it will be shown (strings), plus lists for models, checks and lift tests."""
    target, info = choose_target(client, target)
    money = bool(info.get("is_money"))
    per1 = _per_dollar if money else (lambda v: f"{max(float(v), 0):.3f}")
    unit = "back" if money else f"{info.get('result_name', 'results')}"

    advice = _optional(client, "channel_advice")
    advice = advice[(advice["target"] == target) & (advice["campaign"] == campaign)] if len(advice) else advice
    if advice.empty:
        return None
    a = advice.iloc[0]
    names = list(_optional(client, "channel_advice")["campaign"].unique())
    facts = {"client": style.client_label(client), "target": target, "money": money, "unit": unit,
             "channel": style.campaign_name(campaign), "platform": style.platform_name(a["platform"]),
             "verdict": a["verdict"], "headline": a["headline"], "why": style.clean_names(str(a["why"]), names),
             "light": a.get("light", "green") if pd.notna(a.get("light", None)) else "green",
             "share": f"{float(a['spend_share']):.0%}" if pd.notna(a["spend_share"]) else None,
             "next_middle": per1(float(a["next_dollar"])) if pd.notna(a["next_dollar"]) else None}

    be = break_even(client, target)
    facts["break_even"] = per1(be["value"]) if money and be["value"] else None

    ads = load_table(client, "ads_daily")
    mine = ads[ads["campaign"] == campaign]
    if len(mine):
        last = pd.to_datetime(ads["date"]).max()
        recent = mine[pd.to_datetime(mine["date"]) > last - pd.Timedelta(days=91)]
        facts["monthly_spend"] = style.money(recent["spend"].sum() / 91 * DAYS_PER_MONTH)
        value = mine["conv_value" if money else "conversions"].sum()
        facts["platform_claim"] = per1(value / mine["spend"].sum()) if mine["spend"].sum() > 0 and value > 0 else None

    models, fit = _counted_models(client, target)
    results = _optional(client, "model_results")
    rows = []
    if len(results):
        r = results[(results["target"] == target) & (results["campaign"] == campaign)].set_index("model")
        for m in models:
            if m in r.index:
                x = r.loc[m]
                rows.append({"model": style.model_name(m), "code": m, "average": per1(x["roi"]), "next": per1(x["mroi"]),
                             "average_low": per1(x["roi_low"]), "average_high": per1(x["roi_high"]),
                             "next_low": per1(x["mroi_low"]), "next_high": per1(x["mroi_high"]),
                             "decay": x.get("adstock_decay"),
                             "_avg_low": float(x["roi_low"]), "_avg_high": float(x["roi_high"]),
                             "_avg": float(x["roi"]), "_next": float(x["mroi"]),
                             "_next_low": float(x["mroi_low"]), "_next_high": float(x["mroi_high"])})
    facts["models"] = rows
    if rows:
        facts["next_span"] = (per1(min(x["_next"] for x in rows)), per1(max(x["_next"] for x in rows)))
        facts["next_range"] = (per1(min(x["_next_low"] for x in rows)), per1(max(x["_next_high"] for x in rows)))
        facts["average_span"] = (per1(min(x["_avg"] for x in rows)), per1(max(x["_avg"] for x in rows)))
        # A straight-line model's next $1 always equals its average, so it says nothing about this question.
        curved = [x for x in rows if abs(x["_next"] - x["_avg"]) > 0.01 * max(abs(x["_avg"]), 1e-9)]
        below = sum(x["_next"] < x["_avg"] for x in curved)
        facts["next_vs_average"] = ("mixed" if not curved else "less" if below == len(curved)
                                    else "more" if below == 0 else "mixed")

    checks = _optional(client, "trust_check")
    if len(checks):
        c = checks[(checks["target"] == target) & (checks["campaign"] == campaign)
                   & checks["status"].isin(["amber", "red"])]
        facts["checks"] = [style.clean_names(str(x), names) for x in c.sort_values("status", ascending=False)["reason"]
                           if pd.notna(x)]
    else:
        facts["checks"] = []

    tests = _optional(client, "lift_tests")
    facts["lift_tests"] = []
    if len(tests):
        tests = tests[(tests["campaign"] == campaign) & (tests["target"] == target)]
        learned = fit[["model", "calibrated_on"]].dropna() if len(fit) else pd.DataFrame(columns=["model", "calibrated_on"])
        for _, t in tests.sort_values("start_date").iterrows():
            spend = abs(float(t["spend_change"])) if pd.notna(t["spend_change"]) else float(t["spend_in_test"])
            if not spend:
                continue
            mid, half = float(t["incremental_result"]) / spend, 1.645 * float(t["standard_error"]) / spend
            by = [style.model_name(m) for m, cal in zip(learned["model"], learned["calibrated_on"])
                  if m in models and t["test_id"] in str(cal).split(",")]
            facts["lift_tests"].append({"when": f"{pd.Timestamp(t['start_date']):%b %Y}",
                                        "type": str(t["test_type"]) if pd.notna(t["test_type"]) else "",
                                        "measured": per1(mid), "low": per1(mid - half), "high": per1(mid + half),
                                        "learned_by": by, "_mid": mid, "_low": mid - half, "_high": mid + half})

    plan = _optional(client, "test_plan")
    facts["next_test"] = None
    if len(plan):
        p = plan[(plan["target"] == target) & (plan["campaign"] == campaign)]
        if len(p) and p.iloc[0]["test"] != "none":
            p = p.iloc[0]
            facts["next_test"] = {"test": TEST_NAMES.get(p["test"], p["test"]), "design": str(p["design"]),
                                  "start": _day(p["start_date"]), "end": _day(p["end_date"]),
                                  "settles": SETTLES.get(p["measure"], p["measure"])}
    return facts


def _names(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def why_advice(facts):
    """Template writer (option A): a short explanation of one channel's advice, in markdown."""
    if not facts:
        return "There is no advice for this channel yet: run the models first (Run everything)."
    f, out = facts, []
    size = [x for x in (f"{f['share']} of your ad spend" if f.get("share") else "",
                        f"about {f['monthly_spend']} a month lately" if f.get("monthly_spend") else "") if x]
    out.append(f"**{f['headline']}** for {f['channel']} ({f['platform']}" + (f"; {', '.join(size)}" if size else "") + ").")
    out.append(f"**Why:** {f['why']}")

    if f["models"]:
        each = "; ".join(f"{m['model']} {m['next']}" for m in f["models"])
        out.append(f"**What each model says the next $1 brings {f['unit']}:** {each}. "
                   f"Their 90% ranges together run from {f['next_range'][0]} to {f['next_range'][1]}.")
        if f["next_vs_average"] in ("less", "more"):
            lo, hi = f["average_span"]
            avg = lo if lo == hi else f"{lo} to {hi}"
            out.append(f"**Overall vs the next dollar:** on average, each $1 already spent here brings {f['unit']} "
                       f"{avg} (by model). The next $1 brings {f['next_vs_average']}"
                       + (": the models think returns fall as spend grows here (the channel is nearer its limit)."
                          if f["next_vs_average"] == "less" else
                          ": the models think the channel is still on the steep part of its curve.")
                       + " The advice follows the next $1, because that's what a budget change buys.")

    out.append(f"**How sure we are:** {LIGHT_WORDS.get(f['light'], LIGHT_WORDS['amber'])}"
               + ("" if f["light"] == "green" or not f["checks"] else "\n" + "\n".join(f"- {c}" for c in f["checks"])))

    for t in f["lift_tests"]:
        kind = {"holdout": "holdout ", "budget_change": "budget "}.get(t["type"], "")
        text = (f"**Your {kind}lift test ({t['when']})** measured {t['measured']} {f['unit']} per $1 "
                f"(90% range {t['low']} to {t['high']}).")
        if t["type"] == "holdout":
            text += " A holdout measures what the channel earns overall, not what the next $1 brings."
        if t["learned_by"]:
            text += f" {_names(t['learned_by'])} learned from it."
        out.append(text)

    if f["next_test"]:
        n = f["next_test"]
        out.append(f"**What would settle it:** {n['test']}, {n['start']} to {n['end']}: {n['design']} "
                   f"It would show {n['settles']}.")
    elif f["light"] != "green":
        out.append("**What would settle it:** a lift test on this channel (see Experiments).")

    if f.get("platform_claim"):
        out.append(f"**{_owner(f['platform'])} own report:** {f['platform_claim']} {f['unit']} per $1. Platforms count every "
                   "sale their ads touched, including people who would have bought anyway, so TrueMix doesn't use it.")
    return "\n\n".join(out)


# ---------------------------------------------------------------- the number check (for any writer)
CONVENTIONS = {"$1", "90%"}          # the unit ("per $1") and TrueMix's range size, not results
NUMBER = re.compile(r"[−-]?\$\d+(?:,\d{3})*(?:\.\d+)?[KM]?|\d+(?:\.\d+)?%")


def _fact_texts(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _fact_texts(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _fact_texts(v)
    elif isinstance(value, str):
        yield value


def check_numbers(text, facts):
    """Money amounts and percentages in an answer that don't appear in the facts sheet (should be none)."""
    known = " ".join(_fact_texts(facts))
    allowed = set(NUMBER.findall(known)) | CONVENTIONS
    return [n for n in NUMBER.findall(text) if n not in allowed and n.lstrip("−-") not in allowed]


if __name__ == "__main__":
    from src.core.paths import client_from_command_line
    client = client_from_command_line()
    advice = load_table(client, "channel_advice")
    wanted = sys.argv[2:3] or list(advice["campaign"].unique())
    for campaign in wanted:
        f = channel_facts(client, campaign)
        text = why_advice(f)
        print(f"\n===== {campaign} =====\n{text}")
        if f and check_numbers(text, f):
            print("NUMBERS NOT IN THE FACTS:", check_numbers(text, f))
