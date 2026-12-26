"""
answers.py: answers to the question list (config/glossary.json) from saved results only (AI Copilot module,
option A: facts sheet + template; 2026-12-20). Every answer goes through explain.check_numbers.

Built: every channel question (advice, why, return, break_even, saturation, contribution, carry_over,
platform_claim, next_test); break_even and saturation read the response curves (curves.py).

Run from the project folder:  python -m src.copilot.answers [client] [campaign] [question]
"""

import sys

import pandas as pd

from src.app import style
from src.copilot.curves import SATURATION_SHARE, limits
from src.copilot.explain import _counted_models, _optional, _per_dollar, channel_facts, check_numbers, why_advice
from src.core.profiles import break_even, choose_target
from src.core.spend import spend_today_and_seen

DAYS_PER_MONTH = 365.25 / 12
STRAIGHT_NOTE = ("The {names} draws a straight line (each $1 brings back the same at any spend level), so it can't show "
                 "this point.")


def _month(per_day):
    return style.money(per_day * DAYS_PER_MONTH)


def limits_facts(client, campaign, target=None):
    """Facts for 'how much more before it stops paying back?' and 'when does it saturate?'."""
    target, info = choose_target(client, target)
    base = channel_facts(client, campaign, target)
    if base is None:
        return None
    money = bool(info.get("is_money"))
    be = break_even(client, target)["value"] if money else None
    levels = spend_today_and_seen(client)
    if campaign not in levels.index:
        return None
    today, seen = float(levels.loc[campaign, "today"]), float(levels.loc[campaign, "seen"])
    models, _ = _counted_models(client, target)
    curves = _optional(client, "response_curves")
    curves = curves[(curves["target"] == target) & (curves["campaign"] == campaign)] if len(curves) else curves

    rows = []
    for m in models:
        curve = curves[curves["model"] == m]
        if len(curve) < 3:
            continue
        L = limits(curve, today, be)
        row = {"model": style.model_name(m), "straight": L["straight"], "curve_end": _month(L["curve_end"])}
        for key in ("break_even", "saturation"):
            v = L[key]
            row[key] = v if v is None or isinstance(v, str) else _month(v)
            row[f"_{key}"] = v
            row[f"{key}_beyond_seen"] = isinstance(v, float) and v > seen
            row[f"{key}_vs_today"] = (None if v is None else "past" if v == "never" or (isinstance(v, float) and v <= today)
                                      else "room")
            if isinstance(v, float) and v > today:
                row[f"{key}_room"] = _month(v - today)
        share = L["share_of_best"]
        row["share_of_best"] = None if share is None or L["straight"] else f"{max(share, 0):.0%}"
        row["_share"] = share
        rows.append(row)
    return {**base, "target": target, "be_value": base.get("break_even"), "today": _month(today), "seen": _month(seen),
            "limits": rows, "saturation_share": f"{SATURATION_SHARE:.0%}"}


def _names(items):
    items = list(items)
    return "" if not items else items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _spend_line(f):
    return (f"**{f['channel']}: you spend about {f['today']} a month now** (the most over any 4 weeks: about "
            f"{f['seen']} a month).")


def answer_break_even(f):
    """How much more can I spend before it stops paying back?"""
    if not f:
        return "There are no model results for this channel yet: run the models first (Run everything)."
    if not f["be_value"]:
        return ("Break-even needs revenue as the target (it compares what the next $1 brings back with $1 divided by "
                "your profit margin). With orders as the target, see what each $1 brings instead.")
    curved = [r for r in f["limits"] if not r["straight"]]
    straight = [r["model"] for r in f["limits"] if r["straight"]]
    out = [_spend_line(f),
           f"**Where it stops paying back:** the spend level after which the next $1 brings back less than your "
           f"break-even of {f['be_value']}."]
    if not curved:
        out.append("No model with a curved response has results for this channel yet.")
        return "\n\n".join(out)

    lines = []
    for r in curved:
        v = r["break_even"]
        if v == "never":
            lines.append(f"- {r['model']}: never: the next $1 stays below {f['be_value']} at every spend level it shows.")
        elif v == "beyond":
            lines.append(f"- {r['model']}: not within its curve: still above {f['be_value']} at {r['curve_end']} a month.")
        else:
            where = (f"about {r['break_even_room']} a month more than today" if r["break_even_vs_today"] == "room"
                     else "already below today's spend")
            lines.append(f"- {r['model']}: about {v} a month ({where}).")
    out.append("**Each model's middle answer:**\n" + "\n".join(lines))

    past = [r["model"] for r in curved if r["break_even_vs_today"] == "past"]
    room = [r for r in curved if r["break_even_vs_today"] == "room"]
    if not room:
        text = ("**What it means:** every model puts this point at or below today's spend: by their middle answers, "
                f"extra money here already brings back less than {f['be_value']} per $1.")
        never = [r["model"] for r in curved if r["break_even"] == "never"]
        if never:
            text += (f" For {_names(never)}, that's true at any spend level, so at your margin the extra dollars on "
                     "this channel don't pay for themselves on their own.")
    elif not past:
        rooms = [r["break_even_room"] for r in room if r.get("break_even_room")]
        text = ("**What it means:** every model sees room before that point"
                + (f": {_names(rooms)} a month more, by model." if rooms else "."))
    else:
        text = (f"**What it means:** the models disagree on whether you're past it: {_names(past)} "
                f"{'says' if len(past) == 1 else 'say'} yes; {_names(r['model'] for r in room)} "
                f"{'says' if len(room) == 1 else 'say'} no.")
    out.append(text)

    notes = []
    if any(r["break_even_beyond_seen"] for r in curved):
        notes.append(f"Points above {f['seen']} a month are beyond anything this channel has spent over 4 weeks, "
                     "so they're the models' guesses.")
    if straight:
        notes.append(STRAIGHT_NOTE.format(names=_names(straight)))
    notes.append(f"These are middle answers; the advice (**{f['headline']}**) also weighs how sure the models are, "
                 "and a budget test is what would settle it.")
    out.append(" ".join(notes))
    return "\n\n".join(out)


def _position(share):
    if share is None:
        return ""
    if share < 0.25:
        return "close to its limit"
    if share < 0.6:
        return "well into diminishing returns"
    return "with plenty of room left on its curve"


def answer_saturation(f):
    """When does extra spend stop doing anything?"""
    if not f:
        return "There are no model results for this channel yet: run the models first (Run everything)."
    curved = [r for r in f["limits"] if not r["straight"]]
    straight = [r["model"] for r in f["limits"] if r["straight"]]
    out = [_spend_line(f),
           f"**Where it stops doing much:** the spend level after which the next $1 brings back less than "
           f"{f['saturation_share']} of the most it ever does on this channel."]
    if not curved:
        out.append("No model with a curved response has results for this channel yet.")
        return "\n\n".join(out)

    lines = []
    for r in curved:
        v = r["saturation"]
        if v in ("beyond", "never") or v is None:
            point = f"not within its curve (up to {r['curve_end']} a month)"
        elif r["saturation_vs_today"] == "past":
            point = f"about {v} a month, at or below today's spend"
        else:
            point = f"about {v} a month ({r['saturation_room']} a month more than today)"
        today = (f"; today the next $1 brings back {r['share_of_best']} of its best, {_position(r['_share'])}"
                 if r["share_of_best"] else "")
        lines.append(f"- {r['model']}: {point}{today}.")
    out.append("**Each model's middle answer:**\n" + "\n".join(lines))

    found = [r for r in curved if isinstance(r["_saturation"], float)]
    if not found:
        out.append("**What it means:** no model reaches that point within the spend levels it shows (about twice "
                   "the most this channel has had), so by their reading it isn't maxed out. Beyond "
                   f"{f['seen']} a month the models are guessing.")
    elif all(r["saturation_vs_today"] == "past" for r in found) and len(found) == len(curved):
        out.append("**What it means:** every model says this channel is already at that point: extra money here "
                   "does very little.")
    else:
        out.append(f"**What it means:** {_names(r['model'] for r in found)} "
                   f"{'reaches' if len(found) == 1 else 'reach'} that point within its curve; the others don't. "
                   "The models disagree on how close the limit is.")
    if any(r["saturation_beyond_seen"] for r in curved):
        out.append(f"Points above {f['seen']} a month are beyond anything this channel has spent over 4 weeks, so "
                   "they're the models' guesses.")
    if straight:
        out.append(STRAIGHT_NOTE.format(names=_names(straight)))
    out.append("For budget decisions the break-even point matters more: extra money stops paying for itself well "
               "before a channel is maxed out.")
    return "\n\n".join(out)


# ---------------------------------------------------------------- the other channel questions (2026-12-21)
def _per1(facts):
    return _per_dollar if facts["money"] else (lambda v: f"{max(float(v), 0):.3f}")


def _sales_change(lo, hi):
    """'fall by $2.7K to $18K' / 'rise by ...' / 'change by −$1.2K to +$3.4K'; amounts under $100 read as $0."""
    m = lambda v: "$0" if abs(v) < 100 else style.money(abs(v))
    lo, hi = sorted(0.0 if abs(v) < 100 else v for v in (lo, hi))
    if hi <= 0:
        return f"fall by {_span(m(hi), m(lo))}"
    if lo >= 0:
        return f"rise by {_span(m(lo), m(hi))}"
    return f"change by −{m(lo)} to +{m(hi)}"


def _span(lo, hi):
    """'$1.20 to $3.40'; '1 to 4 days' when both share a unit word; one value when they're equal."""
    if lo == hi:
        return lo
    a, b = str(lo).split(" ", 1), str(hi).split(" ", 1)
    if len(a) == 2 and len(b) == 2 and a[1].rstrip("s") == b[1].rstrip("s"):
        return f"{a[0]} to {hi}"
    return f"{lo} to {hi}"


def answer_advice(f):
    """Should I spend more or less on this channel?"""
    if not f:
        return "There is no advice for this channel yet: run the models first (Run everything)."
    out = [f"**{f['headline']}** for {f['channel']}.", f['why']]
    if f["light"] == "green":
        out.append("The checks found nothing worrying, so the answer stands as it is.")
    else:
        out.append("The models aren't fully sure about this channel (ask \"why\" for the details).")
    if f.get("next_test"):
        n = f["next_test"]
        out.append(f"To settle it: {n['test']}, {n['start']} to {n['end']}.")
    return "\n\n".join(out)


def return_facts(client, campaign, target=None):
    f = channel_facts(client, campaign, target)
    if f and not f["money"] and f["models"]:                 # orders: what one extra order costs in ads
        cost = lambda v: style.money(1 / v) if v > 0 else None
        for r in f["models"]:
            r["cost_next"] = cost(r["_next"])
    return f


def answer_return(f):
    """What does each $1 on this channel bring back?"""
    if not f or not f["models"]:
        return "There are no model results for this channel yet: run the models first (Run everything)."
    out = [f"**What each $1 on {f['channel']} brings {f['unit']}** (only the extra sales the ads caused, compared "
           "with spending nothing on it):"]
    lines = [f"- {r['model']}: {r['average']} on average (90% range {r['average_low']} to {r['average_high']}); "
             f"the next $1: {r['next']} ({r['next_low']} to {r['next_high']})" for r in f["models"]]
    out.append("\n".join(lines))
    lo, hi = f["average_span"]
    nlo, nhi = f["next_span"]
    text = (f"**In short:** on average {_span(lo, hi)} per $1, depending on the model; the next $1 brings "
            f"{_span(nlo, nhi)}.")
    if f.get("break_even"):
        text += (f" Your break-even is {f['break_even']}: budget changes follow the next $1, and the advice "
                 f"(**{f['headline']}**) compares it with that line.")
    out.append(text)
    if not f["money"] and all(r.get("cost_next") for r in f["models"]):
        out.append("**Cost per extra order** (from the next $1): " +
                   "; ".join(f"{r['model']} {r['cost_next']}" for r in f["models"]) + ".")
    for t in f["lift_tests"]:
        out.append(f"Your lift test ({t['when']}) measured {t['measured']} per $1 ({t['low']} to {t['high']}).")
    if f.get("platform_claim"):
        out.append(f"{f['platform']} reports {f['platform_claim']} per $1 for itself; it counts sales that would "
                   "have happened anyway, so it's higher.")
    return "\n\n".join(out)


def pays_back_facts(client, campaign, target=None):
    """Did the money already spent come back above break-even? Average return per $1 vs the break-even line."""
    f = return_facts(client, campaign, target)
    if not f or not f["models"] or not f["money"]:
        return f
    be = break_even(client, f["target"])
    f["break_even_text"] = be["text"]
    line = be["value"]
    for r in f["models"]:
        r["pays"] = ("yes" if r["_avg_low"] > line else "no" if r["_avg_high"] < line
                     else "probably" if r["_avg"] > line else "probably not")
    says = {r["pays"] for r in f["models"]}
    middles_above = all(r["_avg"] > line for r in f["models"])
    middles_below = all(r["_avg"] < line for r in f["models"])
    f["pays_back"] = ("yes" if says == {"yes"} else "no" if says == {"no"}
                      else "probably" if middles_above else "probably not" if middles_below else "unclear")
    f["test_says"] = None                     # a holdout lift test measures the overall return directly
    for t in f["lift_tests"]:
        if t["type"] == "holdout":
            t["pays"] = "yes" if t["_low"] > line else "no" if t["_high"] < line else "unclear"
            f["test_says"] = t
    return f


PAYS_WORDS = {"yes": "above break-even", "no": "below break-even",
              "probably": "above break-even in the middle, but the range dips below",
              "probably not": "below break-even in the middle, but the range reaches above"}


def answer_pays_back(f):
    """Is this channel paying for itself (the money already spent)?"""
    if not f or not f["models"]:
        return "There are no model results for this channel yet: run the models first (Run everything)."
    if not f["money"]:
        return ("Break-even only applies when the target is revenue. For orders, see what each extra order costs "
                "in ads:\n\n" + answer_return(f))
    out = [f"**Is {f['channel']} paying for itself?** Your break-even is {f['break_even_text']}. Here is what each "
           "$1 spent on it so far brought back on average (only the extra sales the ads caused):"]
    out.append("\n".join(f"- {r['model']}: {r['average']} (90% range {r['average_low']} to {r['average_high']}): "
                          f"{PAYS_WORDS[r['pays']]}" for r in f["models"]))
    lo, hi = f["average_span"]
    verdict = {
        "yes": f"**Yes.** Every model says the money spent on {f['channel']} came back above your break-even.",
        "no": (f"**No.** Every model says the money spent on {f['channel']} came back below your break-even: the "
               f"ads do bring extra sales ({_span(lo, hi)} per $1), but not enough to cover your product costs too."),
        "probably": (f"**Probably yes.** Every model's middle answer is above your break-even, but not every range "
                     "is, so it isn't certain."),
        "probably not": (f"**Probably not.** Every model's middle answer is below your break-even ({_span(lo, hi)} "
                         "per $1), but not every range is, so it isn't certain."),
        "unclear": (f"**Not clear.** The models disagree: their middle answers run from {_span(lo, hi)} per $1, on "
                    "both sides of your break-even."),
    }[f["pays_back"]]
    t = f.get("test_says")
    if t:
        where = {"yes": "above your break-even", "no": "below your break-even",
                 "unclear": "a range that reaches both sides of your break-even"}[t["pays"]]
        lead = {"yes": "**Yes, by your lift test.** ", "no": "**No, by your lift test.** "}.get(t["pays"], "")
        learned = f" {' and '.join(t['learned_by'])} learned from it." if t["learned_by"] else ""
        verdict = (f"{lead}Your holdout lift test ({t['when']}) measured {t['measured']} per $1 (90% range "
                   f"{t['low']} to {t['high']}): {where}. A test measures this directly, so it is the strongest "
                   f"evidence here.{learned}" + ("" if lead else "\n\n" + verdict))
    out.append(verdict)
    nlo, nhi = f["next_span"]
    out.append(f"**That is the money already spent.** Whether to spend more or less depends on the *next* $1, "
               f"which brings back {_span(nlo, nhi)} by the models; the advice (**{f['headline']}**) follows that.")
    return "\n\n".join(out)


def contribution_facts(client, campaign, target=None):
    """Revenue the channel drives per month (last 91 days of each model's split) and its share of revenue."""
    f = channel_facts(client, campaign, target)
    if not f:
        return None
    models, fit = _counted_models(client, f["target"])
    split = _optional(client, "model_decomposition")
    rows = []
    if len(split):
        split = split[(split["target"] == f["target"]) & split["model"].isin(models)]
        split["date"] = pd.to_datetime(split["date"])
        grains = dict(zip(fit["model"], fit["grain"])) if "grain" in fit else {}
        for m in models:
            mine = split[split["model"] == m]
            if mine.empty or campaign not in set(mine["component"]):
                continue
            recent = mine[mine["date"] > mine["date"].max() - pd.Timedelta(days=91)]
            days = recent["date"].nunique() * (7 if grains.get(m) == "weekly" else 1)
            own = recent.loc[recent["component"] == campaign, "contribution"].sum()
            total = recent["contribution"].sum()
            rows.append({"model": style.model_name(m), "monthly": style.money(own / days * DAYS_PER_MONTH),
                         "share": f"{own / total:.0%}" if total else None,
                         "_monthly": own / days * DAYS_PER_MONTH, "_share": own / total if total else None})
    f["contribution"] = rows
    if rows:
        f["contribution_span"] = (style.money(min(r["_monthly"] for r in rows)), style.money(max(r["_monthly"] for r in rows)))
        shares = [r["_share"] for r in rows if r["_share"] is not None]
        f["share_span"] = (f"{min(shares):.0%}", f"{max(shares):.0%}") if shares else None
    return f


def answer_contribution(f):
    """What does this channel bring in each month, and what would I lose if I switched it off?"""
    if not f or not f.get("contribution"):
        return "There are no model results for this channel yet: run the models first (Run everything)."
    lo, hi = f["contribution_span"]
    out = [f"**{f['channel']} brings in about {_span(lo, hi)} a month** in extra revenue (last 3 months, by model)"
           + (f", {_span(*f['share_span'])} of your revenue." if f.get("share_span") else ".")]
    out.append("\n".join(f"- {r['model']}: {r['monthly']} a month" + (f" ({r['share']} of revenue)" if r["share"] else "")
                         for r in f["contribution"]))
    amounts = [r["_monthly"] for r in f["contribution"] if r["_monthly"] > 0]
    if len(amounts) > 1 and max(amounts) > 2 * min(amounts):
        out.append("**The models disagree a lot here:** the largest answer is more than twice the smallest, so "
                   "treat the range, not any one number, as the answer.")
    out.append("**If you switched it off**, you would lose roughly that much, not all at once: part of its effect "
               "carries over for a while after the ads stop. You would also save its spend"
               + (f" (about {f['monthly_spend']} a month)." if f.get("monthly_spend") else ".")
               + " A holdout lift test (ads off for part of the audience) measures this directly.")
    return "\n\n".join(out)


def _days(periods):
    return f"{max(round(periods), 1)} day{'s' if round(periods) > 1 else ''}" if periods < 14 else f"{periods / 7:.0f} weeks"


def carry_over_facts(client, campaign, target=None):
    """How long the effect lasts: per model, the days until half (and 90%) of an ad's effect has faded."""
    import math
    f = channel_facts(client, campaign, target)
    if not f:
        return None
    _, fit = _counted_models(client, f["target"])
    grains = dict(zip(fit["model"], fit["grain"])) if "grain" in fit else {}
    rows = []
    for r in f["models"]:
        d = r.get("decay")
        if d is None or pd.isna(d):
            continue
        d = float(d)
        unit = 7 if grains.get(r["code"]) == "weekly" else 1
        if d <= 0.001:
            half, most = 0.5 * unit, 1.0 * unit
        else:
            half, most = math.log(0.5) / math.log(d) * unit, math.log(0.1) / math.log(d) * unit
        rows.append({"model": r["model"], "half": _days(half), "most": _days(most), "weekly": unit == 7,
                     "_half": half, "_most": most})
    f["carry"] = rows
    if rows:
        f["half_span"] = (_days(min(r["_half"] for r in rows)), _days(max(r["_half"] for r in rows)))
        f["most_span"] = (_days(min(r["_most"] for r in rows)), _days(max(r["_most"] for r in rows)))
    return f


def answer_carry_over(f):
    """How long does this channel keep working after the ads run?"""
    if not f or not f.get("carry"):
        return "There are no model results for this channel yet: run the models first (Run everything)."
    out = [f"**{f['channel']}'s ads keep working for a while after they run:** half of their effect has faded after "
           f"about {_span(*f['half_span'])}, and 90% within {_span(*f['most_span'])} (by model)."]
    out.append("\n".join(f"- {r['model']}: half gone after {r['half']}, 90% after {r['most']}" for r in f["carry"]))
    notes = ["**What it means:** when you pause or cut it, sales fall over the following days rather than at once; "
             "a test on this channel should run long enough for that (TrueMix's tests run 4 to 6 weeks)."]
    if any(r["weekly"] for r in f["carry"]):
        notes.append("The models that work in weeks can't see effects shorter than a week, so for them a short "
                     "carry-over shows as \"within the same week\".")
    out.append(" ".join(notes))
    return "\n\n".join(out)


def answer_platform_claim(f):
    """Is the platform's own number right?"""
    if not f:
        return "There is no advice for this channel yet: run the models first (Run everything)."
    if not f.get("platform_claim"):
        return f"{f['platform']} doesn't report sales for {f['channel']} in your export, so there is nothing to compare."
    out = [f"**{f['platform']} reports {f['platform_claim']} per $1** for {f['channel']} (its own conversion value "
           "divided by spend, over the whole period)."]
    if f["models"]:
        lo, hi = f["average_span"]
        out.append(f"**TrueMix's models measure {_span(lo, hi)} per $1**: only the sales the ads caused.")
    out.append("**Why they differ:** a platform counts every sale its ads touched, including people who would have "
               "bought anyway (for example someone searching your brand name), and each platform counts the same "
               "sale for itself. So platform numbers are usually higher, and adding them up across platforms "
               "counts some sales twice. TrueMix doesn't use them.")
    if f["lift_tests"]:
        t = f["lift_tests"][-1]
        out.append(f"**The best referee is your lift test** ({t['when']}): it measured {t['measured']} per $1 "
                   f"({t['low']} to {t['high']}).")
    else:
        out.append("**The best referee would be a lift test** on this channel (see Experiments).")
    return "\n\n".join(out)


def next_test_facts(client, campaign, target=None):
    f = channel_facts(client, campaign, target)
    if not f:
        return None
    plan = _optional(client, "test_plan")
    f["plan"] = None
    if len(plan):
        p = plan[(plan["target"] == f["target"]) & (plan["campaign"] == campaign)]
        if len(p):
            p = p.iloc[0]
            per1 = _per1(f)
            num = lambda v: None if pd.isna(v) else float(v)
            f["plan"] = {"test": p["test"], "rank": int(p["rank"]), "total": int(len(plan[plan["target"] == f["target"]])),
                         "spend_change": style.money(abs(num(p["spend_change"]))) if num(p["spend_change"]) else None,
                         "spend_direction": "less" if (num(p["spend_change"]) or 0) < 0 else "more",
                         "sales": (_sales_change(num(p["sales_change_low"]), num(p["sales_change_high"]))
                                   if num(p["sales_change_low"]) is not None and num(p["sales_change_high"]) is not None
                                   else None),
                         "now_low": per1(p["now_low"]) if num(p["now_low"]) is not None else None,
                         "now_high": per1(p["now_high"]) if num(p["now_high"]) is not None else None,
                         "after_low": per1(p["after_low"]) if num(p["after_low"]) is not None else None,
                         "after_high": per1(p["after_high"]) if num(p["after_high"]) is not None else None}
    return f


def answer_next_test(f):
    """Which test would settle this channel, and when?"""
    if not f:
        return "There is no advice for this channel yet: run the models first (Run everything)."
    n, p = f.get("next_test"), f.get("plan")
    if not n or not p:
        return (f"No test is planned for {f['channel']}: the models agree well enough, or it isn't spending now. "
                "See Experiments for the full test plan.")
    out = [f"**{n['test'].capitalize()}, {n['start']} to {n['end']}** (number {p['rank']} of {p['total']} in your "
           "test plan).", f"**How:** {n['design']}"]
    money = []
    if p["spend_change"]:
        money.append(f"about {p['spend_change']} {p['spend_direction']} ad spend over the test")
    if p["sales"]:
        money.append(f"sales expected to {p['sales']} over the test (across the models)")
    if money:
        out.append("**What it costs:** " + "; ".join(money) + ".")
    text = f"**What it settles:** {n['settles']}."
    if p["now_low"] and p["now_high"]:
        text += f" Today the models' answers run from {p['now_low']} to {p['now_high']}"
        text += (f"; after the test, roughly {p['after_low']} to {p['after_high']} (an estimate)." if p["after_low"]
                 and p["after_high"] else ".")
    out.append(text)
    return "\n\n".join(out)


# ---------------------------------------------------------------- whole-business questions (2026-12-21)
VERDICT_GROUPS = (("grow", "Room to grow (safe to add up to 10%)"), ("keep", "Keep as is for now"),
                  ("trim", "Consider trimming (the next $1 is below your break-even)"),
                  ("wait", "Don't move money yet"), ("paused", "Paused"))


def business_facts(client, campaign=None, target=None):
    """Facts shared by the business questions: the advice per channel, the models, the break-even."""
    target, info = choose_target(client, target)
    money = bool(info.get("is_money"))
    advice = _optional(client, "channel_advice")
    advice = advice[advice["target"] == target] if len(advice) else advice
    if advice.empty:
        return None
    per1 = _per_dollar if money else (lambda v: f"{max(float(v), 0):.3f}")
    be = break_even(client, target)["value"] if money else None
    channels = [{"channel": style.campaign_name(a["campaign"]), "code": a["campaign"], "verdict": a["verdict"],
                 "headline": a["headline"], "light": a.get("light", "green"),
                 "next": per1(a["next_dollar"]) if pd.notna(a["next_dollar"]) else None,
                 "_next": float(a["next_dollar"]) if pd.notna(a["next_dollar"]) else None,
                 "share": f"{float(a['spend_share']):.0%}" if pd.notna(a["spend_share"]) else None}
                for _, a in advice.iterrows()]
    models, fit = _counted_models(client, target)
    return {"client": style.client_label(client), "target": target, "money": money, "per1": per1,
            "break_even": per1(be) if be else None, "channels": channels, "models": models, "fit": fit,
            "names": list(advice["campaign"])}


def answer_extra_budget(f):
    """Where would extra budget do most good?"""
    if not f:
        return "There are no results yet: run the models first (Run everything)."
    groups = [f"- {label}: {_names(names)}" for verdict, label in VERDICT_GROUPS
              if (names := [c["channel"] for c in f["channels"] if c["verdict"] == verdict])]
    out = ["**Where extra budget is safe to add, by What to do's answers:**\n" + "\n".join(groups)]
    grow = [c for c in f["channels"] if c["verdict"] == "grow"]
    if not grow:
        out.append("**No channel is clearly above your break-even for its next $1 right now**"
                   + (f" ({f['break_even']})" if f["break_even"] else "")
                   + ", so extra money may not pay for itself at your margin. It can still grow sales.")
    out.append("**How TrueMix handles extra money:** it doesn't pick a split for you. In tests, the models' own pick "
               "sometimes lost money, so Budget planner → Add budget starts from an even spread, lets you type your "
               "own split and shows the range of outcomes across the models.")
    return "\n\n".join(out)


def ranking_facts(client, campaign=None, target=None):
    f = business_facts(client, campaign, target)
    if not f:
        return None
    results = _optional(client, "model_results")
    if len(results):
        r = results[(results["target"] == f["target"]) & results["model"].isin(f["models"])]
        for c in f["channels"]:
            mine = r[r["campaign"] == c["code"]]
            if len(mine):
                c["_avg_lo"], c["_avg_hi"] = float(mine["roi"].min()), float(mine["roi"].max())
                c["avg_span"] = _span(f["per1"](c["_avg_lo"]), f["per1"](c["_avg_hi"]))
                c["_next_lo"], c["_next_hi"] = float(mine["mroi"].min()), float(mine["mroi"].max())
                c["next_span"] = _span(f["per1"](c["_next_lo"]), f["per1"](c["_next_hi"]))
    ranked = sorted([c for c in f["channels"] if "_next_lo" in c], key=lambda c: -(c["_next"] or 0))
    clear = [(a["channel"], b["channel"]) for i, a in enumerate(ranked) for b in ranked[i + 1:]
             if a["_next_lo"] > b["_next_hi"]]
    f.update(ranked=ranked, clear=clear)
    return f


def answer_ranking(f):
    """Which channels are worth it?"""
    if not f or not f["ranked"]:
        return "There are no results yet: run the models first (Run everything)."
    out = ["**What the next $1 brings back, channel by channel** (the middle of the models' answers, then their "
           "range; budget moves depend on this):"]
    out.append("\n".join(f"- {c['channel']}: about {c['next']} ({c['next_span']}); overall {c['avg_span']} per $1 "
                         f"· {c['headline']}" for c in f["ranked"]))
    if f["break_even"]:
        out.append(f"Your break-even is {f['break_even']} per $1.")
    if f["clear"]:
        out.append("**Where the order is clear** (every model agrees): " +
                   "; ".join(f"{a} ahead of {b}" for a, b in f["clear"][:5]) + ".")
    else:
        out.append("**The order isn't clear:** the models' answers overlap for every pair of channels, so TrueMix "
                   "doesn't rank them. A lift or budget test on the biggest channels would settle it (see Experiments).")
    return "\n\n".join(out)


def _split_shares(client, f, months=12):
    """Per counted model: share of revenue from baseline, promotions and ads over the last 12 months."""
    split = _optional(client, "model_decomposition")
    rows = []
    if split.empty:
        return rows
    split = split[(split["target"] == f["target"]) & split["model"].isin(f["models"])].copy()
    split["date"] = pd.to_datetime(split["date"])
    grains = dict(zip(f["fit"]["model"], f["fit"]["grain"])) if "grain" in f["fit"] else {}
    for m in f["models"]:
        mine = split[split["model"] == m]
        if mine.empty:
            continue
        mine = mine[mine["date"] > mine["date"].max() - pd.Timedelta(days=round(months * DAYS_PER_MONTH))]
        days = mine["date"].nunique() * (7 if grains.get(m) == "weekly" else 1)
        total = mine["contribution"].sum()
        if not total:
            continue
        base = mine.loc[mine["component"] == "baseline", "contribution"].sum()
        promo = mine.loc[mine["component"] == "promotions", "contribution"].sum()
        ads = mine.loc[~mine["component"].isin(["baseline", "promotions", "interaction"]), "contribution"].sum()
        rows.append({"model": style.model_name(m), "baseline": f"{base / total:.0%}", "promotions": f"{promo / total:.0%}",
                     "ads": f"{ads / total:.0%}", "promo_month": style.money(promo / days * DAYS_PER_MONTH),
                     "_baseline": base / total, "_promotions": promo / total, "_ads": ads / total})
    return rows


def split_facts(client, campaign=None, target=None):
    f = business_facts(client, campaign, target)
    if not f:
        return None
    f["split"] = _split_shares(client, f)
    if f["split"]:
        pct = lambda k: _span(f"{min(r['_' + k] for r in f['split']):.0%}", f"{max(r['_' + k] for r in f['split']):.0%}")
        f["baseline_span"], f["promotions_span"], f["ads_span"] = pct("baseline"), pct("promotions"), pct("ads")
    events = _optional(client, "marketing_events")
    if len(events):
        events["date"] = pd.to_datetime(events["date"])
        promos = events[(events["event_type"] == "promotion")
                        & (events["date"] > events["date"].max() - pd.Timedelta(days=365))]
        f["promo_days"] = int(promos["date"].nunique())
        f["promo_names"] = list(dict.fromkeys(promos["name"].dropna().astype(str)))[:6]
    return f


def answer_baseline(f):
    """How much of my sales would happen without any ads?"""
    if not f or not f.get("split"):
        return "There are no results yet: run the models first (Run everything)."
    out = [f"**About {f['baseline_span']} of your revenue would happen without the ads TrueMix measures** (the last "
           f"12 months, by model). Promotions add {f['promotions_span']} and the ads {f['ads_span']}."]
    out.append("\n".join(f"- {r['model']}: without ads {r['baseline']}, promotions {r['promotions']}, ads {r['ads']}"
                         for r in f["split"]))
    out.append("**What \"without ads\" covers:** brand strength, word of mouth, organic search, seasons and growth. "
               "Models that give more to the baseline give less credit to the ads, which is the main reason their "
               "returns differ.")
    return "\n\n".join(out)


def answer_promotions(f):
    """What did my promotions add?"""
    if not f or not f.get("split"):
        return "There are no results yet: run the models first (Run everything)."
    if f.get("promo_days") == 0 or "promo_days" not in f:
        return ("TrueMix has no promotions calendar for the last 12 months. If you ran sales or discounts, upload "
                "them (Run → Add new data files): without them the models may credit the ads for promotion spikes.")
    out = [f"**Your promotions added about {f['promotions_span']} of revenue** over the last 12 months (by model), "
           f"across {f['promo_days']} sale days" + (f" ({_names(f['promo_names'])})." if f.get("promo_names") else ".")]
    out.append("\n".join(f"- {r['model']}: {r['promotions']} of revenue, about {r['promo_month']} a month"
                         for r in f["split"]))
    out.append("This counts the extra sales during sales and discounts, before the cost of the discount itself. "
               "Because TrueMix measures them separately, the ads aren't credited for promotion spikes.")
    return "\n\n".join(out)


def trust_facts(client, campaign=None, target=None):
    f = business_facts(client, campaign, target)
    if not f:
        return None
    counts = {k: sum(c["light"] == k for c in f["channels"]) for k in ("green", "amber", "red")}
    f["lights"] = {k: str(v) for k, v in counts.items()}
    f["doubtful"] = [c["channel"] for c in f["channels"] if c["light"] in ("amber", "red")]
    f["red"] = [c["channel"] for c in f["channels"] if c["light"] == "red"]
    checks = _optional(client, "trust_check")
    f["business_doubts"] = []
    if len(checks):
        b = checks[(checks["target"] == f["target"]) & (checks["level"] == "business") & checks["status"].isin(["amber", "red"])]
        f["business_doubts"] = [style.clean_names(str(x), f["names"]) for x in b["reason"] if pd.notna(x)]
    actions = _optional(client, "trust_actions")
    f["actions"] = ([style.clean_names(str(a), f["names"]) for a in
                     actions[actions["target"] == f["target"]].sort_values("rank")["action"]] if len(actions) else [])
    f["calibrated"] = sorted({str(x) for x in f["fit"].get("calibrated_on", pd.Series(dtype=str)).dropna() if str(x)})
    return f


def answer_trust(f):
    """Can I trust these numbers?"""
    if not f:
        return "There are no results yet: run the models first (Run everything)."
    n = len(f["channels"])
    g, a, r = (f["lights"][k] for k in ("green", "amber", "red"))
    red = "none is" if r == "0" else f"{r} {'is' if r == '1' else 'are'}"
    lead = (f"None of the {n} channels is free of doubts" if g == "0" else
            f"All {n} channels are free of doubts" if g == str(n) else f"{g} of {n} channels are free of doubts")
    out = [f"**{lead}: {a} {'has' if a == '1' else 'have'} doubts, and {red} marked \"don't move money yet\".**"
           if g != str(n) else f"**{lead}.**"]
    if f["doubtful"]:
        out.append(f"Doubts on: {_names(f['doubtful'])}. Ask \"why\" about any of them for the reasons.")
    if f["business_doubts"]:
        out.append("**About the business as a whole:**\n" + "\n".join(f"- {d}" for d in f["business_doubts"]))
    else:
        out.append("The checks on the business as a whole (history, noise, promotions, unexplained weeks) found "
                   "nothing worrying.")
    out.append("**What TrueMix can and can't promise:** the models predicted the hidden last months well (see Model "
               "accuracy), but good predictions don't prove each channel's return is right. That's why every "
               "answer is a range across several models, and why lift tests matter"
               + (f": {_names(f['calibrated'])} already taught the models." if f["calibrated"] else "."))
    if f["actions"]:
        out.append("**What would help most:**\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(f["actions"][:3], 1)))
    return "\n\n".join(out)


def changes_facts(client, campaign=None, target=None):
    target, _ = choose_target(client, target)
    log = _optional(client, "refresh_log")
    log = log[log["target"] == target] if len(log) else log
    f = {"target": target, "runs": len(log)}
    if len(log):
        last = log.iloc[-1]
        f.update(when=f"{pd.Timestamp(last['refreshed_at']):%d %b %Y at %H:%M}".lstrip("0"),
                 data_updated=bool(last["data_updated"]),
                 auto_fixed=str(int(last["auto_fixed"])) if pd.notna(last["auto_fixed"]) else "0",
                 waiting=str(int(last["waiting_issues"])) if pd.notna(last["waiting_issues"]) else "0",
                 run=[style.model_name(m.strip()) for m in str(last["models_run"]).split(",") if pd.notna(last["models_run"]) and m.strip()],
                 refused=[style.model_name(m.strip()) for m in str(last["models_refused"]).split(",") if pd.notna(last["models_refused"]) and m.strip()],
                 unchanged=[style.model_name(m.strip()) for m in str(last["models_unchanged"]).split(",") if pd.notna(last["models_unchanged"]) and m.strip()],
                 note=str(last["note"]) if pd.notna(last["note"]) else "")
    ads = _optional(client, "ads_daily")
    if len(ads):
        f["data_to"] = f"{pd.to_datetime(ads['date']).max():%d %b %Y}".lstrip("0")
    return f


def answer_changes(f):
    """What changed since the last refresh?"""
    if not f or not f["runs"]:
        return "TrueMix hasn't been refreshed yet: press Run everything (Run page) to start."
    out = [f"**Last refresh: {f['when']}.** " + ("New data were published" if f["data_updated"] else
                                                   "No new data were published") +
           (f" (your data now run to {f['data_to']})." if f.get("data_to") else ".")]
    lines = []
    if f["auto_fixed"] != "0":
        lines.append(f"- {f['auto_fixed']} clear error(s) fixed automatically (identical duplicate rows).")
    if f["waiting"] != "0":
        lines.append(f"- {f['waiting']} data issue(s) waiting for a decision: the last approved data stayed in use.")
    if f["run"]:
        lines.append(f"- Models re-run: {_names(f['run'])}.")
    if f["unchanged"]:
        lines.append(f"- Already up to date, not re-run: {_names(f['unchanged'])}.")
    if f["refused"]:
        lines.append(f"- Refused (didn't pass their checks; earlier results not used): {_names(f['refused'])}.")
    if lines:
        out.append("\n".join(lines))
    if f["note"]:
        out.append(f["note"])
    out.append("TrueMix doesn't keep earlier advice yet, so it can't list which answers moved; that comes later.")
    return "\n\n".join(out)


def data_quality_facts(client, campaign=None, target=None):
    report = _optional(client, "dq_report")
    if report.empty:
        return None
    rows = [{"check": r["check"], "status": r["status"], "issues": str(int(r["issues"])) if pd.notna(r["issues"]) else "0",
             "kept": str(int(r["kept"])) if "kept" in r and pd.notna(r["kept"]) else "0", "what": str(r["what_it_checks"])}
            for _, r in report.iterrows()]
    return {"checks": rows, "passed": str(sum(r["status"] == "pass" for r in rows)), "total": str(len(rows)),
            "kept": str(sum(int(r["kept"]) for r in rows))}


def answer_data_quality(f):
    """Is my data okay?"""
    if not f:
        return "TrueMix hasn't checked your data yet: press Run everything (Run page)."
    problems = [r for r in f["checks"] if r["status"] != "pass"]
    out = [f"**{f['passed']} of {f['total']} data checks pass** on the data the models use (after the fixes you approved)."]
    if problems:
        out.append("\n".join(f"- {r['check']} ({'needs fixes' if r['status'] == 'fail' else 'needs a look'}): "
                             f"{r['issues']} issue(s). {r['what']}" for r in problems))
    if f["kept"] != "0":
        out.append(f"{f['kept']} flagged item(s) were reviewed and kept on purpose (for example a real sales push).")
    out.append("Data health shows every check; Data preparation shows each file and every fix.")
    return "\n\n".join(out)


def define_facts(client, campaign=None, target=None, term=None):
    from src.copilot.understand import load_glossary
    concept = load_glossary()["concepts"].get(term or "")
    return {"term": term, **concept} if concept else None


def answer_define(f):
    if not f:
        return "That term isn't in TrueMix's dictionary yet."
    text = f"**{f['label']}:** {f['means']}"
    if f.get("note"):
        text += f"\n\n{f['note']}"
    return text


ANSWERS = {"advice": (channel_facts, answer_advice),
           "why": (channel_facts, why_advice),
           "return": (return_facts, answer_return),
           "pays_back": (pays_back_facts, answer_pays_back),
           "break_even": (limits_facts, answer_break_even),
           "saturation": (limits_facts, answer_saturation),
           "contribution": (contribution_facts, answer_contribution),
           "carry_over": (carry_over_facts, answer_carry_over),
           "platform_claim": (channel_facts, answer_platform_claim),
           "next_test": (next_test_facts, answer_next_test),
           "extra_budget": (business_facts, answer_extra_budget),
           "ranking": (ranking_facts, answer_ranking),
           "baseline": (split_facts, answer_baseline),
           "promotions": (split_facts, answer_promotions),
           "trust": (trust_facts, answer_trust),
           "changes": (changes_facts, answer_changes),
           "data_quality": (data_quality_facts, answer_data_quality)}


def answer(client, question, campaign=None, target=None, term=None):
    """(markdown, facts) for one question (about one channel, the business, or a term); the text has passed
    the number check."""
    if question == "define":
        facts = define_facts(client, term=term)
        return answer_define(facts), facts
    if question not in ANSWERS:
        return "TrueMix can't answer that question yet.", None
    facts_of, write = ANSWERS[question]
    facts = facts_of(client, campaign, target)
    text = write(facts)
    if facts and check_numbers(text, facts):         # a writer showed a number that isn't in the facts: refuse
        raise AssertionError(f"Numbers not in the facts: {check_numbers(text, facts)}")
    return text, facts


if __name__ == "__main__":
    from src.core.paths import client_from_command_line
    sys.stdout.reconfigure(encoding="utf-8")            # the Windows console can't show "−" otherwise
    client = client_from_command_line()
    args = sys.argv[2:]
    if args and args[0] in ANSWERS and len(args) == 1:          # a business question: answers <client> <question>
        print(answer(client, args[0])[0])
    else:
        campaigns = args[:1] or list(pd.unique(_optional(client, "channel_advice")["campaign"]))
        questions = args[1:2] or ["break_even", "saturation"]
        for c in campaigns:
            for q in questions:
                print(f"\n===== {c}: {q} =====\n{answer(client, q, c)[0]}")
