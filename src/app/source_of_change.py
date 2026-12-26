"""
source_of_change.py: the dashboard's "What changed" page (2026-12-23, owner's request; marketing review #11).

"Why is revenue up (or down) on the period before?" One bar per driver, from the comparison period's total to
this period's:
  - each campaign (what its ads brought in now vs then, by each model's revenue split)
  - promotions
  - baseline (seasons, trend, holidays and the people who'd buy anyway)
  - not explained (the actual change minus everything the model credits: its miss)
Every model's split is brought to Monday-Sunday weeks, so a period means the same weeks for every model; the
actual totals come from the site (the target), never from the models. Ranges across the models in the table; the
chart shows one model at a time (no model is "best").

Reads saved tables only (site_daily, ads_daily, model_decomposition, model_fit). Light.
"""

import html

import numpy as np
import pandas as pd
import streamlit as st

from src.app import style
from src.app.overview import _current_models, _read
from src.core.profiles import choose_target
from src.core.tables import load_table
from src.visuals import charts

PERIODS = {"Last quarter": 13, "Last 6 months": 26, "Last 12 months": 52}
COMPARE = {"vs the period before": None, "vs the same weeks a year earlier": 52}
LABELS = {"promotions": "Promotions", "baseline": "Baseline", "interaction": "Interaction",
          "not_explained": "Not explained"}
NON_MEDIA = ("promotions", "interaction", "baseline")


def _weekly(table, column, value):
    """Monday-dated weekly totals of `value` per `column`, full weeks only (a daily table needs all 7 days)."""
    t = table.copy()
    t["week"] = t["date"] - pd.to_timedelta(t["date"].dt.day_of_week, unit="D")
    days = t.groupby("week")["date"].nunique()
    weekly_input = days.max() == 1            # already weekly (one date per week)
    full = days.index if weekly_input else days.index[days == 7]
    out = t[t["week"].isin(full)].groupby(["week", column] if column else ["week"])[value].sum()
    return out


def bridge(client, target, models, weeks=52, back=None):
    """The source-of-change table: one row per model x driver with its total before, now and the change.
    weeks: the period's length in full weeks (ending with the last full week every model covers).
    back: weeks between the two periods' ends (None = the period right before; 52 = the same weeks a year earlier).
    Returns (table, info) or (None, reason) when there aren't enough weeks."""
    _, target_info = choose_target(client, target)
    decomposition = _read(client, "model_decomposition", target)
    decomposition = decomposition[decomposition["model"].isin(models)]
    site = load_table(client, "site_daily")
    actual = _weekly(site.assign(all="all"), "all", target_info["column"]).droplevel(1)
    per_model = {m: _weekly(g, "component", "contribution").unstack(fill_value=0.0)
                 for m, g in decomposition.groupby("model")}
    if not per_model:
        return None, "No model results to split the change."
    common = sorted(set.intersection(*(set(t.index) for t in per_model.values())) & set(actual.index))
    back = weeks if back is None else back
    if len(common) < weeks + back:
        return None, (f"Not enough weeks to compare: {len(common)} full weeks, {weeks + back} needed. "
                      "Pick a shorter period.")
    now_weeks, before_weeks = common[-weeks:], common[-weeks - back:len(common) - back]
    rows = []
    for m, t in per_model.items():
        now, before = t.loc[now_weeks].sum(), t.loc[before_weeks].sum()
        for c in t.columns:
            rows.append({"model": m, "driver": c, "before": before[c], "now": now[c]})
        miss_now = actual.loc[now_weeks].sum() - now.sum()
        miss_before = actual.loc[before_weeks].sum() - before.sum()
        rows.append({"model": m, "driver": "not_explained", "before": miss_before, "now": miss_now})
    table = pd.DataFrame(rows)
    table["change"] = table["now"] - table["before"]
    ads = load_table(client, "ads_daily")
    spend = _weekly(ads, "campaign", "spend").unstack(fill_value=0.0)
    spend = spend.reindex(index=common, fill_value=0.0)
    info = {"now": (now_weeks[0], now_weeks[-1] + pd.Timedelta(days=6)),
            "before": (before_weeks[0], before_weeks[-1] + pd.Timedelta(days=6)),
            "actual_now": float(actual.loc[now_weeks].sum()), "actual_before": float(actual.loc[before_weeks].sum()),
            "spend_now": spend.loc[now_weeks].sum(), "spend_before": spend.loc[before_weeks].sum(),
            "is_money": target_info["is_money"], "result_name": target_info["result_name"]}
    return table, info


def _when(a, b):
    return f"{a.day} {a:%b %Y} to {b.day} {b:%b %Y}"


def _name(driver):
    return LABELS.get(driver, style.campaign_name(driver))


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("What changed", f"Why your {info['result_name']} moved, driver by driver.", client)
    models = _current_models(client, target)
    if not models:
        st.info("No up-to-date model results yet. Run the refresh, or ask your analytics team.",
                icon=":material/hourglass_empty:")
        return
    c1, c2 = st.columns([3, 2])
    with c1:
        period = st.segmented_control("Period", list(PERIODS), default="Last 12 months", key="change_period",
                                      label_visibility="collapsed") or "Last 12 months"
    with c2:
        compare = st.segmented_control("Compared with", list(COMPARE), default="vs the period before",
                                       key="change_compare", label_visibility="collapsed") or "vs the period before"
    table, facts = bridge(client, target, models, PERIODS[period], COMPARE[compare])
    if table is None:
        st.info(facts, icon=":material/info:")
        return
    money = facts["is_money"]
    amount = (lambda v: style.money(v)) if money else (lambda v: f"{v:,.0f}")
    signed = lambda v: ("+" if v >= 0 else "−") + amount(abs(v))
    change = facts["actual_now"] - facts["actual_before"]
    st.markdown(f'<p class="cp-card-sub">{_when(*facts["now"])}, compared with {_when(*facts["before"])} '
                "(full Monday to Sunday weeks).</p>", unsafe_allow_html=True)

    ads_rows = table[~table["driver"].isin(NON_MEDIA + ("not_explained",))]
    by_model = table.pivot_table(index="driver", columns="model", values="change", aggfunc="sum")
    media = ads_rows.groupby("model")["change"].sum()
    other = table[table["driver"].isin(NON_MEDIA + ("not_explained",))].groupby("model")["change"].sum()
    rng = lambda s: signed(s.min()) if abs(s.max() - s.min()) < 0.5 else f"{signed(s.min())} to {signed(s.max())}"
    cols = st.columns(4)
    cols[0].metric(f"{info['result_name'].capitalize()} this period", amount(facts["actual_now"]),
                   f"{change / facts['actual_before']:+.1%} (full weeks)" if facts["actual_before"] else None,
                   help="Measured on your site, not the platforms' claims. Full Monday-Sunday weeks only, so the % can "
                        "differ slightly from the Overview's.")
    cols[1].metric("Comparison period", amount(facts["actual_before"]))
    cols[2].metric("Change driven by ads", rng(media),
                   help="What the ads brought in this period minus the comparison period, by each model's split of "
                        "your revenue. Range across the models.")
    cols[3].metric("Change from everything else", rng(other),
                   help="Promotions, the baseline (seasons, trend, people who'd buy anyway) and what no model "
                        "explains. Range across the models.")

    with style.card("bridge", "From the comparison period to this one, driver by driver",
                    help="Each bar is one driver's change. The totals at both ends are your measured revenue; "
                         "'Not explained' is the change the model's split doesn't account for."):
        pick = st.segmented_control("Model", models, default=models[0], format_func=style.model_name,
                                    key="change_model", label_visibility="collapsed") or models[0]
        rows = table[table["model"] == pick].set_index("driver")
        order = sorted([d for d in rows.index if d not in NON_MEDIA + ("not_explained",)],
                       key=lambda d: -abs(rows.loc[d, "change"]))
        order += [d for d in NON_MEDIA if d in rows.index] + ["not_explained"]
        c = style.colors()
        fig = charts.change_bridge_chart([_name(d) for d in order], rows.loc[order, "change"].to_numpy(float),
                                         facts["actual_before"], facts["actual_now"], "Before", "Now",
                                         c["blue"], c["orange"], "#8A94A6", money)
        st.plotly_chart(style.style_figure(fig), width="stretch", theme=None)
        st.caption("Blue bars added to the total, orange bars took away from it; each bar is labelled + or −. "
                   "Baseline = seasons, trend, holidays and people who'd buy anyway.")

    with style.card("drivers", "Every driver, across the models",
                    help="The middle is the median of the models' answers; the range runs from the lowest to the "
                         "highest. Spend is your actual ad spend in the two periods."):
        out = []
        for d in order:
            values = by_model.loc[d].dropna()
            spend = ""
            if d in facts["spend_now"].index:
                a, b = facts["spend_now"][d], facts["spend_before"][d]
                spend = f"{style.money(a)} vs {style.money(b)}" + (f" ({a / b - 1:+.0%})" if b else "")
            out.append({"Driver": _name(d), "Ad spend, now vs before": spend,
                        "Change (middle of the models)": signed(float(np.median(values))),
                        "Range across the models": rng(values)})
        st.markdown(style.table(pd.DataFrame(out), right=("Change (middle of the models)", "Range across the models")),
                    unsafe_allow_html=True)
        spread = media.max() - media.min()
        st.caption("The total change is measured; how it splits between drivers is each model's estimate, and the "
                   f"models' answers for the ads differ by {amount(spread)}. Read the ranges, not one number."
                   + (" A big 'not explained' change often means something the models don't know about (an unrecorded "
                      "sale, a stock-out): the Run page asks about such weeks." if
                      by_model.loc["not_explained"].abs().max() > 0.25 * abs(change) else ""))
