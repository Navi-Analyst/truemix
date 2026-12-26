"""
budget_planner.py: the dashboard's "Budget planner" page, written for a channel manager.

Two questions, one page:
  - "Shift within the same budget": the CONSENSUS plan from src/planning/optimizer.py: small shifts
    (default at most 10% per campaign) that every model expects to help. Checked before it was shown
    (docs/benchmarks/2026-12-16-careful-planner-*.md): never lost money in 23 of 23 test datasets.
  - "Add budget" (e.g. 5% more): starts from spreading the extra money evenly (in proportion to today's
    budgets) and lets the user type their own split. The models' own pick was NOT shown, because it lost
    to the even spread in 1 of 23 test datasets (docs/benchmarks/2026-12-16-extra-budget-*.md).
  - "Cut budget" (2026-12-23, e.g. 5% less): the same, mirrored: starts from an even cut. The models' own
    pick lost to the even cut on the demo (docs/benchmarks/2026-12-23-budget-cut-*.md), so it isn't shown.
Both show the expected impact on the target (revenue or orders) as the range across the models, with
the warning that real gains were smaller than the models expected in every test.

The user's own limits per campaign (keep fixed, largest increase, largest decrease) apply straight
away and can be saved to settings.json for the next refresh. Light: reads saved tables only, and the
planner's search takes a second or two.
"""

import html
import json

import numpy as np
import pandas as pd
import streamlit as st

from src.app import style
from src.core.errors import UserError
from src.core.paths import client_paths, list_clients
from src.core.profiles import break_even, choose_target, client_settings, guardrails, profit_margin
from src.core.tables import load_table
from src.planning import optimizer
from src.visuals import charts

DAYS_PER_MONTH = 30.4
MODES = ["Shift within the same budget", "Add budget", "Cut budget"]


def _month(daily):
    return daily * DAYS_PER_MONTH


def _m(daily):
    """A daily amount as a monthly one in dollars, rounded to $10, e.g. '$51,120'."""
    return f"${round(abs(daily) * DAYS_PER_MONTH, -1):,.0f}"


def _amount(x, is_money, sign=False):
    text = f"{abs(x):,.0f}" if is_money else f"{abs(x):,.0f} orders"
    text = ("$" + text) if is_money else text
    return (("+" if x >= 0 else "−") + text) if sign else text


@st.cache_resource(show_spinner=False)
def _context(client, target, own_limits):
    """The planner's inputs (curves, today's spend ...) for these limits; cached per set of limits."""
    return optimizer.setup(client, target, campaigns=json.loads(own_limits))


@st.cache_data(show_spinner="Working out the shifts...")
def _plans(client, target, own_limits, extra):
    ctx = _context(client, target, own_limits)
    plans, parts, even = optimizer.make_plans(ctx, extra)
    return {k: np.asarray(v) for k, v in plans.items()}, np.asarray(even), (parts[0], parts[1])


def _revenue_per_month(client, info):
    site = load_table(client, "site_daily").sort_values("date")
    return float(site[info["column"]].tail(optimizer.RECENT_DAYS).mean() * DAYS_PER_MONTH)


def _profit_line(ctx, proposed, client):
    """'Profit: -$a to +$b a month', the range across the models, if a profit margin is set (else "").
    Profit change = extra revenue x margin - extra ad spend."""
    margin = profit_margin(client)
    if margin is None or not ctx["info"]["is_money"]:
        return ""
    extra_spend = _month(np.asarray(proposed, float).sum() - ctx["today"].sum())
    profits = sorted(_month(v) * margin - extra_spend for v in optimizer.impact(ctx, proposed).values())
    sign = lambda v: ("+" if v >= 0 else "−") + style.money(abs(v))
    rng = sign(profits[0]) if abs(profits[-1] - profits[0]) < 1 else f"{sign(profits[0])} to {sign(profits[-1])}"
    after = "after the extra ad spend" if extra_spend >= 0 else "counting the ad money saved"
    return f"Profit: {rng} a month (at your {margin:.0%} margin, {after})"


def _impact_line(ctx, proposed, info, client):
    """'Revenue: +$a to +$b a month (+x% to +y%)', the range across the models."""
    changes = sorted(_month(v) for v in optimizer.impact(ctx, proposed).values())
    total = _revenue_per_month(client, info)
    lo, hi = changes[0], changes[-1]
    pct = ""
    if total:
        a, b = f"{lo / total:+.1%}", f"{hi / total:+.1%}"
        pct = f" ({a if a == b else f'{a} to {b}'} of your {info['result_name']})"
    return lo, hi, f"{_amount(lo, info['is_money'], True)} to {_amount(hi, info['is_money'], True)} a month{pct}"


def _limits_editor(client, spend, rules, locked):
    """The editable table of the user's own limits. Returns the limits as {campaign: {...}}."""
    own = rules.get("campaigns", {}) or {}
    default = round(rules["max_change"] * 100)
    table = pd.DataFrame({
        "Campaign": [style.campaign_name(c) for c in spend.index],
        "Platform": [style.platform_name(p) for p in spend["platform"]],
        "Average monthly budget": [round(_month(v), -1) for v in spend["today"]],
        "Keep fixed": [bool(own.get(c, {}).get("lock", False)) for c in spend.index],
        "Max increase %": [round(100 * own.get(c, {}).get("max_increase", rules["max_change"])) for c in spend.index],
        "Max decrease %": [round(100 * own.get(c, {}).get("max_decrease", rules["max_change"])) for c in spend.index],
    })
    edited = st.data_editor(
        table, hide_index=True, width="stretch", key=f"limits_{client}",
        disabled=["Campaign", "Platform", "Average monthly budget"],
        column_config={
            "Average monthly budget": st.column_config.NumberColumn(format="$%,.0f",
                                                                    help="Average of the last 91 days, per month."),
            "Keep fixed": st.column_config.CheckboxColumn(help="This campaign's budget can't change (e.g. a contract)."),
            "Max increase %": st.column_config.NumberColumn(min_value=0, max_value=100, step=1, format="%d%%"),
            "Max decrease %": st.column_config.NumberColumn(min_value=0, max_value=100, step=1, format="%d%%"),
        })
    if locked:
        st.caption("Kept fixed automatically (the models can't be trusted on them yet, see What to do): "
                   + ", ".join(sorted(locked)) + ".")
    limits, internal = {}, {style.campaign_name(c): c for c in spend.index}
    for _, r in edited.iterrows():
        entry = {}
        if r["Keep fixed"]:
            entry["lock"] = True
        if r["Max increase %"] != default:
            entry["max_increase"] = float(r["Max increase %"]) / 100
        if r["Max decrease %"] != default:
            entry["max_decrease"] = float(r["Max decrease %"]) / 100
        if entry:
            limits[internal[r["Campaign"]]] = entry
    if style.read_only():
        st.caption(style.READ_ONLY_NOTE)
    elif st.button("Save these limits for next time", icon=":material/save:"):
        path = client_paths(client)["root"] / "settings.json"
        settings = client_settings(client)
        settings.setdefault("guardrails", {})["campaigns"] = limits
        path.write_text(json.dumps(settings, indent=2))
        st.success("Saved. The refresh and this page will use them from now on.", icon=":material/check_circle:")
    return limits


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Budget planner", f"Where your budget works hardest for your {info['result_name']}.", client)
    try:
        base = optimizer.setup(client, target)
    except (UserError, FileNotFoundError):
        st.info("No up-to-date model results yet. Run the refresh "
                f"(python -m src.refresh {client}), or ask your analytics team.", icon=":material/hourglass_empty:")
        return
    rules, spend, locked = guardrails(client), base["spend"], base["locked"]

    first = MODES[2] if style.role() == "Executive" else MODES[0]   # executives arrive from "trim" (review 2026-12-25 #6)
    mode = st.segmented_control("What do you want to plan?", MODES, default=first) or first
    extra = 0.0
    if mode == MODES[1]:
        extra = st.slider("How much more budget?", 1, 20, 5, format="%d%%") / 100
    elif mode == MODES[2]:
        extra = -st.slider("How much less budget?", 1, 20, 5, format="%d%%") / 100

    with st.expander("Your limits: keep a budget fixed, or set how far each campaign may move",
                     icon=":material/tune:", expanded=bool(rules.get("campaigns"))):
        st.caption(f"Each campaign can move up to {round(rules['max_change'] * 100)}% unless you say otherwise. "
                   "Tick \"Keep fixed\" for budgets you can't change (a contract, a committed flight).")
        own = _limits_editor(client, spend, rules, locked)
    own_key = json.dumps(own, sort_keys=True)
    try:
        plans, even, (lo, hi) = _plans(client, target, own_key, extra)
    except UserError as problem:
        st.warning(str(problem), icon=":material/block:")
        return
    ctx = _context(client, target, own_key)
    today = ctx["today"]

    if mode == MODES[0]:
        _same_budget(ctx, plans["consensus"], today, info, client)
    elif mode == MODES[1]:
        _add_budget(ctx, even, hi, today, extra, info, client)
    else:
        _cut_budget(ctx, even, lo, today, -extra, info, client)

    with st.expander("Each model's own plan (for your analytics team)", icon=":material/analytics:"):
        own_plans = pd.DataFrame({"Campaign": [style.campaign_name(c) for c in spend.index]})
        for m, rec in plans.items():
            if m != "consensus":
                own_plans[style.model_name(m)] = [f"{r / t - 1:+.0%}" if t > 0 else "paused"    # no spend today
                                                  for r, t in zip(rec, today)]
        st.markdown(style.table(own_plans, right=tuple(own_plans.columns[1:])), unsafe_allow_html=True)
        st.caption("Change in each campaign's budget if you followed one model alone. They often disagree, which is "
                   "why the page only suggests moves that every model supports.")


def _rows(campaigns, platforms, today, new, why=None):
    rows = []
    for k, c in enumerate(campaigns):
        shift = new[k] - today[k]
        kind = "same" if abs(shift) < 1 else ("more" if shift > 0 else "less")
        detail = (f"Stays at {_m(today[k])} a month." if kind == "same" else
                  f"{'Add' if shift > 0 else 'Take out'} {_m(shift)} a month: {_m(today[k])} → {_m(new[k])}.")
        if why and why.get(c):
            detail += f" {why[c]}"
        rows.append({"title": f"{style.campaign_name(c)} · {style.platform_name(platforms[k])}", "detail": detail, "verdict": kind,
                     "share": f"{shift / today[k]:+.0%}" if kind != "same" and today[k] else ""})
    order = {"more": 0, "less": 1, "same": 2}
    return sorted(rows, key=lambda r: order[r["verdict"]])


def _download(spend, today, plan, client, label):
    table = pd.DataFrame({"campaign": spend.index, "platform": spend["platform"].to_numpy(),
                          "today_per_month": np.round(_month(today), 2), "planned_per_month": np.round(_month(plan), 2)})
    table["change"] = table["planned_per_month"] - table["today_per_month"]
    st.download_button("Download plan (CSV)", table.to_csv(index=False), file_name=f"truemix_plan_{client}_{label}.csv",
                       mime="text/csv", icon=":material/download:")


KEEP_VS_SHIFT = ("\"Keep as is\" on What to do means the models can't tell whether spending more or less on that "
                 "channel would pay for itself on its own. This plan answers a different question: with the same total "
                 "budget, where does the money do better? Every model expects these shifts, taken together, to bring "
                 "in more, and no channel moves more than 10%, so they are a small, safe step.")


def _advice(client, target):
    try:
        advice = load_table(client, "channel_advice")
    except (FileNotFoundError, UserError):
        return {}
    return advice[advice["target"] == target].set_index("campaign")["verdict"].to_dict()


def _keep_but_moved(client, ctx, campaigns, today, plan):
    """Campaigns this plan moves although What to do says 'Keep as is' (explained by KEEP_VS_SHIFT)."""
    verdicts = _advice(client, ctx["target"])
    return [c for c, t, p in zip(campaigns, today, plan) if verdicts.get(c) == "keep" and abs(p - t) >= 1]


def _advice_notes(client, ctx, campaigns, today, plan):
    """Per campaign: What to do's answer, so the two pages never look like they disagree; and for a cut to a
    channel whose lift test measured a high return, why that is still consistent (average vs next $1)."""
    from src.app.evidence import holdout_tests
    verdicts = _advice(client, ctx["target"])
    tested = holdout_tests(client, ctx["target"], ctx["models"]) if "models" in ctx else {}
    be = break_even(client, ctx["target"])["value"] or 1.0
    try:
        results = load_table(client, "model_results")
        results = results[(results["target"] == ctx["target"]) & results["model"].isin(ctx.get("models", []))]
    except FileNotFoundError:
        results = pd.DataFrame(columns=["campaign", "mroi"])
    notes = {}
    for c, t, p in zip(campaigns, today, plan):
        v = verdicts.get(c)
        note = f"What to do: {style.VERDICT[v][0]}." if v in style.VERDICT else ""
        test, nxt = tested.get(c), results.loc[results["campaign"] == c, "mroi"]
        if test and p - t <= -1 and test["roi"] > be and len(nxt) and nxt.max() < test["low"]:
            note += (f" Its lift test measured ${test['roi']:.2f} per $1 for the whole channel, but the next $1 brings "
                     f"back less (${nxt.min():.2f}–${nxt.max():.2f} across the {len(nxt)} models the planner uses), which is why moving some of it elsewhere still helps.")
        notes[c] = note.strip()
    return notes


def _below_break_even_but_growing(client, ctx, campaigns, today, plan):
    """Campaigns this plan grows although What to do says 'trim' (below break-even): both can be right
    (the mix improves, the total is too high), but the page says so instead of looking contradictory."""
    try:
        advice = load_table(client, "channel_advice")
    except (FileNotFoundError, UserError):
        return []
    trim = set(advice.loc[(advice["target"] == ctx["target"]) & (advice["verdict"] == "trim"), "campaign"])
    return [c for c, t, p in zip(campaigns, today, plan) if c in trim and p - t >= 1]


def _same_budget(ctx, plan, today, info, client):
    spend = ctx["spend"]
    moved = _month(np.clip(plan - today, 0, None).sum())
    lo, hi, line = _impact_line(ctx, plan, info, client)
    cols = st.columns(4)
    cols[0].metric("Monthly budget", style.money(_month(today.sum())))
    cols[1].metric("Money to move", style.money(moved),
                   help=f"{moved / _month(today.sum()):.1%} of the monthly budget changes campaign.")
    cols[2].metric("Campaigns to change", int((np.abs(plan - today) >= 1).sum()))
    fmt = (lambda v: ("+" if v >= 0 else "") + style.money(v)) if info["is_money"] else (lambda v: f"{v:+,.0f}")
    cols[3].metric(f"Models expect ({info['result_name']} per month)",     # not a forecast (review 2026-12-25 #7)
                   fmt(lo) if abs(hi - lo) < 1 else f"{fmt(lo)} – {fmt(hi)}",
                   help="Expected change, from the most cautious model to the most optimistic. Real gains in our tests "
                        "were smaller than the models expected.")
    st.markdown('<p class="cp-card-sub" style="margin-top:-.4rem">What the models expect, not a forecast: in every '
                "test with known answers, the real gain was smaller (often several times smaller).</p>",
                unsafe_allow_html=True)
    left, right = st.columns([1, 1])
    with left:
        with style.card("plan_chart", "Today vs suggested", help="Monthly budget per campaign."):
            names = [style.campaign_name(c) for c in spend.index]
            fig = charts.plan_chart(names, _month(today), _month(plan), "Suggested")
            st.plotly_chart(style.style_figure(fig), width="stretch", theme=None)
    with right:
        with style.card("shifts", "Suggested shifts", help="Only moves that every model expects to help, within your limits."):
            why = _advice_notes(client, ctx, spend.index, today, plan)
            for c in spend.index:
                if ctx["rules"]["campaigns"].get(c, {}).get("lock") or c in ctx["locked"]:
                    why[c] = "Kept fixed. " + why.get(c, "")
            st.markdown(style.advice_list(_rows(spend.index, spend["platform"].tolist(), today, plan, why)),
                        unsafe_allow_html=True)
            if _keep_but_moved(client, ctx, spend.index, today, plan):
                st.markdown(f'<p class="cp-card-sub">Why can a channel marked "Keep as is" move? '
                            f"{html.escape(KEEP_VS_SHIFT)}</p>", unsafe_allow_html=True)
    with style.card("impact", f"Expected impact on your {info['result_name']}"):
        st.markdown(f"**{line}**" if moved else "No shift that every model supports within your limits.")
        profit = _profit_line(ctx, plan, client) if moved else ""
        if profit:
            st.markdown(f"**{profit}**")
        below = _below_break_even_but_growing(client, ctx, spend.index, today, plan)
        if below:
            st.info(f"{', '.join(style.campaign_name(c) for c in below)}: What to do suggests trimming "
                    f"{'this channel' if len(below) == 1 else 'these channels'}, because each extra $1 brings back "
                    f"less than your break-even. This plan still moves money in, because inside the same budget "
                    f"{'it is' if len(below) == 1 else 'they are'} among the better places for it. If your total "
                    "budget can come down, cut from the campaigns this plan takes money out of.",
                    icon=":material/info:")
        st.caption("The range runs from the most cautious model to the most optimistic. In every test so far the real "
                   "gain was smaller than the models expected (often several times smaller), so read it as a "
                   "direction, not a forecast. This plan never lost money in our 23 test datasets (test data only, "
                   "not yet a real business).")
        _download(spend, today, plan, client, "same_budget")


def _add_budget(ctx, even, hi, today, extra, info, client):
    spend = ctx["spend"]
    extra_month = _month(today.sum() * extra)
    st.metric("Extra budget to place", f"{style.money(extra_month)} a month",
              help=f"{extra:.0%} on top of today's {style.money(_month(today.sum()))} a month.")
    with style.card("split", "Where should the extra money go?", "Type your own amounts to try a different split.",
                    help="Starts with the extra spread evenly, in proportion to today's budgets and within your limits. "
                         "TrueMix doesn't suggest a split: in our tests the models' own pick lost money once in 23."):
        start = pd.DataFrame({"Campaign": [style.campaign_name(c) for c in spend.index],
                              "Extra per month": [round(_month(e - t), -1) for e, t in zip(even, today)],
                              "Most it can take": [round(_month(h - t), -1) for h, t in zip(hi, today)]})
        edited = st.data_editor(start, hide_index=True, width="stretch", key=f"split_{client}_{extra}",
                                disabled=["Campaign", "Most it can take"],
                                column_config={"Extra per month": st.column_config.NumberColumn(min_value=0, format="$%,.0f"),
                                               "Most it can take": st.column_config.NumberColumn(format="$%,.0f")})
        mine = today + edited["Extra per month"].to_numpy(float) / DAYS_PER_MONTH
        placed = edited["Extra per month"].sum()
        over = edited["Extra per month"].to_numpy(float) > edited["Most it can take"].to_numpy(float) + 10
        if abs(placed - extra_month) > 50:
            st.caption(f"Placed ${placed:,.0f} of ${extra_month:,.0f}"
                       f" ({'add' if placed < extra_month else 'remove'} ${abs(extra_month - placed):,.0f}).")
        if over.any():
            st.warning("Above your limits: " + ", ".join(style.campaign_name(c) for c in spend.index[over]) + ". The models know little about "
                       "spend that high, so their estimate there is a guess.", icon=":material/warning:")
    with style.card("impact", f"Expected impact on your {info['result_name']}"):
        for name, split in (("Your split", mine), ("Even spread", even)):
            lo, hi_, line = _impact_line(ctx, split, info, client)
            added = (split - today).sum() * DAYS_PER_MONTH
            per = f"; about ${lo / added:.2f} to ${hi_ / added:.2f} back per extra $1" if info["is_money"] and added > 0 else ""
            st.markdown(f"**{name}:** {line}{per}")
            profit = _profit_line(ctx, split, client)
            if profit:
                st.caption(profit + ("; positive means the extra budget pays for itself" if name == "Your split" else ""))
        if profit_margin(client) is None and info["is_money"]:
            st.caption("Set your profit margin (Business settings) to see whether the extra budget pays for itself.")
        st.caption("The range runs from the most cautious model to the most optimistic; real gains in our tests were "
                   "smaller than the models expected. The models don't suggest their own split here: in our tests "
                   "their pick beat the even spread in 22 of 23 datasets but was worse in one (a wrong promotion "
                   "calendar misled them), so the choice stays yours. A budget test is the surest way to check.")
        _download(spend, today, mine, client, f"plus_{round(extra * 100)}pct")
    with style.card("split_chart", "Today vs your split", help="Monthly budget per campaign."):
        fig = charts.plan_chart([style.campaign_name(c) for c in spend.index], _month(today), _month(mine), "Your split")
        st.plotly_chart(style.style_figure(fig), width="stretch", theme=None)


def _cut_budget(ctx, even, lo, today, cut, info, client):
    """'We have to cut X%, where?' Starts from the even cut; the user types their own (plan 2026-12-23)."""
    spend = ctx["spend"]
    cut_month = _month(today.sum() * cut)
    st.metric("Budget to take out", f"{style.money(cut_month)} a month",
              help=f"{cut:.0%} of today's {style.money(_month(today.sum()))} a month.")
    trims = [c for c in spend.index if _advice(client, ctx["target"]).get(c) == "trim"]
    with style.card("cut", "Where should the cut come from?", "Type your own amounts to try a different cut.",
                    help="Starts with every campaign cut by the same share, within your limits. TrueMix doesn't "
                         "suggest a cut: in our tests the models' own pick lost money on the sample shop."):
        if trims and info["is_money"]:
            st.caption("What to do says the next $1 is below your break-even on "
                       + ", ".join(style.campaign_name(c) for c in trims)
                       + ": cutting there raises profit even though revenue falls. The profit line below shows it.")
        start = pd.DataFrame({"Campaign": [style.campaign_name(c) for c in spend.index],
                              "Cut per month": [round(_month(t - e), -1) for e, t in zip(even, today)],
                              "Most it can give": [round(_month(t - l), -1) for l, t in zip(lo, today)]})
        edited = st.data_editor(start, hide_index=True, width="stretch", key=f"cut_{client}_{cut}",
                                disabled=["Campaign", "Most it can give"],
                                column_config={"Cut per month": st.column_config.NumberColumn(min_value=0, format="$%,.0f"),
                                               "Most it can give": st.column_config.NumberColumn(format="$%,.0f")})
        cuts = edited["Cut per month"].to_numpy(float)
        mine = np.maximum(today - cuts / DAYS_PER_MONTH, 0)
        taken = cuts.sum()
        over = cuts > edited["Most it can give"].to_numpy(float) + 10
        if abs(taken - cut_month) > 50:
            st.caption(f"Taken out ${taken:,.0f} of ${cut_month:,.0f}"
                       f" ({'take out' if taken < cut_month else 'put back'} ${abs(cut_month - taken):,.0f}).")
        if over.any():
            st.warning("Beyond your limits: " + ", ".join(style.campaign_name(c) for c in spend.index[over])
                       + ". The models know little about spend that low, so their estimate there is a guess.",
                       icon=":material/warning:")
    with style.card("impact", f"Expected impact on your {info['result_name']}"):
        for name, split in (("Your cut", mine), ("Even cut", even)):
            lo_, hi_, line = _impact_line(ctx, split, info, client)
            removed = (today - split).sum() * DAYS_PER_MONTH
            per = (f"; about ${-hi_ / removed:.2f} to ${-lo_ / removed:.2f} of revenue lost per $1 cut"
                   if info["is_money"] and removed > 0 else "")
            st.markdown(f"**{name}:** {line}{per}")
            profit = _profit_line(ctx, split, client)
            if profit:
                st.caption(profit)
        if profit_margin(client) is None and info["is_money"]:
            st.caption("Set your profit margin (Business settings) to see what the cut does to profit.")
        st.caption("The range runs from the most cautious model to the most optimistic; in our tests the real "
                   "changes differed from what the models expected. The models don't suggest their own cut: in our "
                   "tests their pick beat the even cut in 22 of 23 datasets but lost money on the sample shop (every "
                   "model cut YouTube, truly the channel where money works best), so the choice stays yours.")
        _download(spend, today, mine, client, f"minus_{round(cut * 100)}pct")
    with style.card("cut_chart", "Today vs your cut", help="Monthly budget per campaign."):
        fig = charts.plan_chart([style.campaign_name(c) for c in spend.index], _month(today), _month(mine), "Your cut")
        st.plotly_chart(style.style_figure(fig), width="stretch", theme=None)
