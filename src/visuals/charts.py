"""
charts.py: the standard charts, built with plotly from the saved contract tables.

Presentation layer: used by the visual check report now and the Streamlit app later.
It only READS standard tables (and, for demo clients, the answer key); it never
imports a module's code, so it shows exactly what the modules handed over.

  fit_chart(predictions)                     weekly actual vs each model's prediction
  roi_chart(results, kind, truth, lift)      ROI per campaign with ranges (average or next-dollar)
  curves_chart(curves, results, true_curves) response curves per campaign, model vs truth
  split_chart(results, total, truth)         share of revenue from each campaign vs the truth

Colours (validated colour-blind-safe palette): each model keeps its own colour on
every chart; the truth and lift tests are drawn in ink with their own symbols.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.core.stats import Z90

MODEL_COLORS = {"regression": "#257de0", "ridge": "#f47230", "pymc_mmm": "#00b894", "meridian_mmm": "#f2a600",
                "pymc_mmm_uncalibrated": "#ee7fac", "meridian_mmm_uncalibrated": "#008a17"}
MODEL_NAMES = {"regression": "Model 1: simple baseline", "ridge": "Model 2: Robyn method (Python version)",
               "pymc_mmm": "Model 3: PyMC-Marketing", "meridian_mmm": "Model 4: Google Meridian",
               "meridian_mmm_uncalibrated": "Model 4: Google Meridian, without lift test",
               "pymc_mmm_uncalibrated": "Model 3: PyMC-Marketing, without lift test",
               "pymc_mmm_uncalibrated_long": "Model 3: PyMC-Marketing, without lift test (long run)"}
INK, INK_2, GRID, AXIS, SHADE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#efefef"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'


def _color(model):
    return MODEL_COLORS.get(model, INK_2)


def _name(model, names=None):
    return (names or MODEL_NAMES).get(model, model)


def _style(fig, title, subtitle, height=420, top=95):
    fig.update_layout(
        title=dict(text=f"{title}<br><span style='font-size:13px;color:{INK_2}'>{subtitle}</span>", x=0, xanchor="left"),
        template="plotly_white", height=height, font=dict(family=FONT, color=INK, size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(color=INK_2)),
        margin=dict(l=10, r=10, t=top, b=40), hovermode="closest")
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK_2), title_font=dict(color=INK_2))
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK_2), title_font=dict(color=INK_2))
    return fig


def _full_weeks(df):
    """Add a `week` column (Monday start) and drop the part-weeks at either end, which would
    otherwise show as false drops in weekly totals. Rows that are already weekly (one row per week,
    e.g. a weekly model; dated by the week's Monday) are kept as they are."""
    d = df.dropna(subset=["date"]).copy()
    d["week"] = d["date"].dt.to_period("W").dt.start_time
    days = d.groupby("week")["date"].nunique()
    if days.max() == 1:                          # already one row per week
        return d
    return d[d["week"].isin(days[days == 7].index)]


def fit_chart(predictions, result_name="revenue", names=None):
    """Weekly totals: what really happened vs what each model predicted from its training fit.
    Works with daily and weekly models side by side (each is summed to weeks on its own)."""
    weekly = {model: _full_weeks(g).groupby("week")[["actual", "predicted"]].sum()
              for model, g in predictions.groupby("model", sort=False)}
    common_weeks = sorted(set.intersection(*(set(w.index) for w in weekly.values())))
    fig = go.Figure()
    holdout_start = predictions.loc[predictions["is_holdout"].astype(bool), "date"].min()
    if pd.notna(holdout_start):
        fig.add_vrect(x0=holdout_start, x1=predictions["date"].max(), fillcolor=SHADE, line_width=0, layer="below",
                      annotation_text="hidden test period", annotation_position="top left",
                      annotation_font_color=INK_2)
    actual = next(iter(weekly.values()))["actual"].reindex(common_weeks)      # the same for every model
    fig.add_scatter(x=actual.index, y=actual.values, name="actual", mode="lines",
                    line=dict(color=INK, width=2.5), hovertemplate="%{x|%d %b %Y}<br>actual %{y:,.0f}<extra></extra>")
    for model, w in weekly.items():
        w = w.reindex(common_weeks)
        fig.add_scatter(x=w.index, y=w["predicted"].values, name=_name(model, names), mode="lines",
                        line=dict(color=_color(model), width=2),
                        hovertemplate=f"%{{x|%d %b %Y}}<br>{_name(model, names)} %{{y:,.0f}}<extra></extra>")
    fig.update_yaxes(title=f"weekly {result_name}", rangemode="tozero")
    return _style(fig, f"1. Weekly {result_name}: actual vs each model's prediction",
                  "The shaded weeks were hidden from the models. A good fit there is necessary, but it does NOT prove the ROIs are right.")


def roi_chart(results, kind, truth=None, lift_tests=None, break_even=1.0, names=None):
    """ROI per campaign with each model's range. kind = 'average' or 'next' (marginal).
    names: {model code: label} to use instead of the numbered names (the app's friendly names)."""
    est, lo, hi = ("roi", "roi_low", "roi_high") if kind == "average" else ("mroi", "mroi_low", "mroi_high")
    campaigns = sorted(results["campaign"].unique())
    models = list(dict.fromkeys(results["model"]))
    offsets = np.linspace(-0.18, 0.18, len(models)) if len(models) > 1 else [0.0]
    ypos = {c: i for i, c in enumerate(campaigns)}
    fig = go.Figure()
    fig.add_vline(x=break_even, line=dict(color=AXIS, width=1.5, dash="dash"),
                  annotation_text=f"break-even: ${break_even:.2f} back per $1", annotation_position="bottom right",
                  annotation_font_color=INK_2)
    for off, model in zip(offsets, models):
        r = results[results["model"] == model].set_index("campaign").reindex(campaigns)
        fig.add_scatter(
            x=r[est], y=[ypos[c] + off for c in campaigns], mode="markers", name=_name(model, names),
            marker=dict(color=_color(model), size=10, line=dict(color="white", width=2)),
            error_x=dict(type="data", symmetric=False, array=r[hi] - r[est], arrayminus=r[est] - r[lo],
                         color=_color(model), thickness=2, width=0),
            customdata=np.c_[r[lo], r[hi], r["range_type"]], text=campaigns,
            hovertemplate=f"<b>%{{text}}</b><br>{_name(model, names)}: %{{x:.2f}}<br>range %{{customdata[0]:.2f}} to %{{customdata[1]:.2f}}<br>(%{{customdata[2]}})<extra></extra>")
    if truth:
        fig.add_scatter(x=[truth.get(c) for c in campaigns], y=[ypos[c] for c in campaigns], mode="markers",
                        name="truth (demo answer key)", text=campaigns,
                        marker=dict(symbol="diamond", size=11, color=INK, line=dict(color="white", width=2)),
                        hovertemplate="<b>%{text}</b><br>truth: %{x:.2f}<extra></extra>")
    if lift_tests is not None and len(lift_tests):
        lt = lift_tests[lift_tests["campaign"].isin(campaigns)]
        roi = lt["incremental_result"] / lt["spend_in_test"]
        margin = Z90 * lt["standard_error"] / lt["spend_in_test"]         # 90%, like the models
        fig.add_scatter(x=roi, y=[ypos[c] - 0.32 for c in lt["campaign"]], mode="markers", name="lift test (experiment)",
                        marker=dict(symbol="triangle-up", size=11, color=INK, line=dict(color="white", width=2)),
                        error_x=dict(type="data", array=margin, color=INK, thickness=2, width=0),
                        text=lt["test_id"] + ": " + lt["campaign"],
                        hovertemplate="<b>%{text}</b><br>experiment ROI: %{x:.2f}<extra></extra>")
    fig.update_yaxes(tickvals=list(ypos.values()), ticktext=campaigns, autorange="reversed", showgrid=False)
    fig.update_xaxes(title="revenue per $1 of spend", rangemode="tozero", zeroline=False)
    if kind == "average":
        return _style(fig, "2a. Average ROI per campaign (all revenue earned / all spend)",
                      "Dots = model estimates, bars = ranges. Diamonds = the truth; triangles = lift-test experiments.", 470)
    return _style(fig, "2b. Next-dollar ROI per campaign (return on the next 10% of spend)",
                  "This is what budget decisions change. Left of the dashed line, the next dollar earns back less than a dollar.", 470)


def true_curves(truth_campaigns, ads, dates):
    """Demo only: each campaign's true steady-state curve, rebuilt from the answer key and the clean spend."""
    out = {}
    for c in truth_campaigns:
        spend = (ads[ads["campaign"] == c["campaign"]].groupby("date")["spend"].sum().reindex(dates).fillna(0).to_numpy())
        stock = np.zeros(len(spend))
        for t, v in enumerate(spend):
            stock[t] = v + (stock[t - 1] * c["adstock_decay"] if t else 0)
        half = c["half_saturation_x_avg"] * stock.mean()
        hill = lambda x, h=half, k=c["hill_shape"]: x ** k / (x ** k + h ** k)
        scale = c["true_roi"] * spend.sum() / hill(stock).sum()
        out[c["campaign"]] = lambda s, sc=scale, d=c["adstock_decay"], f=hill: sc * f(np.asarray(s) / (1 - d))
    return out


def curves_chart(curves, results, true_curve_fns=None, result_name="revenue"):
    """Response curves: daily result if a campaign spent `x` every day. One small chart per campaign."""
    campaigns = sorted(curves["campaign"].unique())
    cols = 4
    rows = int(np.ceil(len(campaigns) / cols))
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=campaigns, horizontal_spacing=0.06, vertical_spacing=0.16)
    for k, c in enumerate(campaigns):
        row, col = k // cols + 1, k % cols + 1
        for model, g in curves[curves["campaign"] == c].groupby("model", sort=False):
            g = g.sort_values("spend")
            if {"contribution_low", "contribution_high"} <= set(g.columns) and g["contribution_low"].notna().any():
                fig.add_scatter(x=np.r_[g["spend"], g["spend"][::-1]], y=np.r_[g["contribution_high"], g["contribution_low"][::-1]],
                                fill="toself", fillcolor=_color(model), opacity=0.15, line=dict(width=0),
                                hoverinfo="skip", showlegend=False, row=row, col=col)
            fig.add_scatter(x=g["spend"], y=g["contribution"], mode="lines", name=_name(model),
                            line=dict(color=_color(model), width=2), legendgroup=model, showlegend=(k == 0),
                            hovertemplate=f"{_name(model)}<br>spend $%{{x:,.0f}}/day → {result_name} %{{y:,.0f}}/day<extra></extra>",
                            row=row, col=col)
        if true_curve_fns and c in true_curve_fns:
            xs = np.linspace(0, curves.loc[curves["campaign"] == c, "spend"].max(), 60)
            fig.add_scatter(x=xs, y=true_curve_fns[c](xs), mode="lines", name="truth (demo answer key)",
                            line=dict(color=INK, width=2, dash="dash"), legendgroup="truth", showlegend=(k == 0),
                            hovertemplate=f"truth<br>spend $%{{x:,.0f}}/day → {result_name} %{{y:,.0f}}/day<extra></extra>",
                            row=row, col=col)
        level = results.loc[results["campaign"] == c, "mroi_spend_level"]
        if len(level):
            fig.add_vline(x=float(level.iloc[0]), line=dict(color=AXIS, width=1.5, dash="dot"), row=row, col=col)
    fig.update_annotations(font=dict(size=13, color=INK))
    fig.update_xaxes(tickprefix="$", rangemode="tozero")
    fig.update_yaxes(rangemode="tozero")
    _style(fig, f"3. Response curves: daily {result_name} if a campaign spent $x every day",
           "Dotted line = today's spend (last 90 days). Bands = Model 2's range. A curve that flattens early means extra money works poorly.",
           height=300 * rows + 170)
    fig.update_layout(legend=dict(yanchor="top", y=-0.08), margin=dict(b=80))   # legend under the grid, clear of titles
    return fig


def split_chart(decomposition, truth=None):
    """Share of the predicted revenue from each campaign, promotions and the baseline (from each
    model's daily decomposition), next to the truth for demo clients. `truth`: truth.json dict."""
    order = sorted(c for c in decomposition["component"].unique() if c not in ("baseline", "promotions", "interaction"))
    order += [c for c in ("promotions", "interaction", "baseline") if c in set(decomposition["component"])]
    labels = {"baseline": "Baseline (no ads, no sale)", "promotions": "Promotions", "interaction": "Interaction"}
    fig = go.Figure()
    for model, g in decomposition.groupby("model", sort=False):
        totals = g.groupby("component")["contribution"].sum()
        share = totals.reindex(order) / totals.sum()
        fig.add_bar(y=[labels.get(c, c) for c in order], x=share.to_numpy(), orientation="h", name=_name(model),
                    marker_color=_color(model), marker_line=dict(color="white", width=2),
                    hovertemplate=f"{_name(model)}<br>%{{y}}: %{{x:.1%}}<extra></extra>")
    if truth:
        t = {c["campaign"]: c["true_revenue"] for c in truth["campaigns"]}
        t.update(baseline=truth["baseline_revenue"], promotions=truth["promotion_revenue"])
        total = truth["baseline_revenue"] + truth["promotion_revenue"] + truth["media_revenue"]
        fig.add_bar(y=[labels.get(c, c) for c in order], x=[t.get(c, np.nan) / total for c in order], orientation="h",
                    name="truth (demo answer key)", marker_color=INK_2, marker_line=dict(color="white", width=2),
                    hovertemplate="truth<br>%{y}: %{x:.1%}<extra></extra>")
    fig.update_layout(barmode="group", bargap=0.25)
    fig.update_xaxes(tickformat=".0%", title="share of revenue")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _style(fig, "4. Where the revenue came from",
                  "Each campaign's share, promotions and the baseline (sales with no ads and no sale). "
                  "Ask: is the ads' total share believable?", 560)


# ---------------------------------------------------------------
# Data health charts (dashboard "Data health" page)
# ---------------------------------------------------------------
PLATFORM_COLORS = {"google_ads": "#257de0", "meta_ads": "#f47230", "tiktok_ads": "#00b894",
                   "ga4": "#6a4ce2", "promotions": "#f2a600", "lift_tests": "#ee7fac"}


def weekly_trend_chart(df, value, by=None, title="", subtitle="", money=True):
    """Weekly totals of one column, one line per `by` value (e.g. spend per platform)."""
    d = _full_weeks(df)
    fig = go.Figure()
    groups = d.groupby(by, sort=True) if by else [(None, d)]
    for key, g in groups:
        weekly = g.groupby("week")[value].sum()
        color = PLATFORM_COLORS.get(key, INK) if key else MODEL_COLORS["regression"]
        fig.add_scatter(x=weekly.index, y=weekly.values, mode="lines", name=key or value,
                        line=dict(color=color, width=2), showlegend=bool(by),
                        hovertemplate=f"{key or value}<br>week of %{{x|%d %b %Y}}: "
                                      + ("$%{y:,.0f}" if money else "%{y:,.0f}") + "<extra></extra>")
    fig.update_yaxes(rangemode="tozero", tickprefix="$" if money else "")
    return _style(fig, title, subtitle, height=360)


def coverage_chart(coverage):
    """Date coverage per source: a bar for each stretch of days with data; breaks are missing days.
    `coverage` has columns source, start, end (one row per continuous stretch)."""
    sources = list(dict.fromkeys(coverage["source"]))
    fig = go.Figure()
    for s in sources:
        c = coverage[coverage["source"] == s]
        xs, ys = [], []
        for _, r in c.iterrows():
            xs += [r["start"], r["end"], None]
            ys += [s, s, None]
        fig.add_scatter(x=xs, y=ys, mode="lines", line=dict(color=PLATFORM_COLORS.get(s, INK_2), width=14),
                        name=s, showlegend=False, hovertemplate=f"{s}<br>%{{x|%d %b %Y}}<extra></extra>")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return _style(fig, "Date coverage per source", "Each bar runs from the first to the last day of data. "
                  "A break in a bar is a run of missing days.", height=110 + 46 * len(sources))


# ---------------------------------------------------------------
# Overview and Budget planner charts (dashboard, 2026-12-16)
# ---------------------------------------------------------------
BASELINE_GREY, PROMO_YELLOW = "#a9b0bb", "#f2a600"


def contribution_over_time(decomposition, platform_of, platform_names, colors=None, events=None):
    """Weekly revenue split for ONE model, stacked: baseline (grey), promotions, then each ad platform.
    decomposition: one model's rows (date, component, contribution); platform_of: {campaign: platform code}.
    Daily models are summed to Monday-Sunday weeks; part-weeks at either end are dropped.
    events: optional list of {"start", "end", "label", "kind"}: kind "test" = a shaded band (lift test),
    anything else = a dotted line at the start (a special promotion or one-off event), so spikes explain themselves."""
    colors = colors or PLATFORM_COLORS
    d = decomposition.copy()
    d["date"] = pd.to_datetime(d["date"])
    d["group"] = d["component"].map(lambda c: c if c in ("baseline", "promotions", "interaction")
                                    else platform_of.get(c, "other"))
    d["week"] = d["date"] - pd.to_timedelta(d["date"].dt.day_of_week, unit="D")
    days = d.groupby("week")["date"].nunique()
    daily = days.max() > 1
    weekly = d.groupby(["week", "group"])["contribution"].sum().unstack(fill_value=0)
    if daily:
        weekly = weekly[days.reindex(weekly.index) == 7]
    order = [g for g in ["baseline", "interaction", "promotions"] if g in weekly] + \
            sorted(g for g in weekly if g not in ("baseline", "interaction", "promotions"))
    label = {"baseline": "Baseline (no ads, no sale)", "promotions": "Promotions", "interaction": "Interaction"}
    fig = go.Figure()
    for g in order:
        name = label.get(g, platform_names.get(g, g))
        color = {"baseline": BASELINE_GREY, "promotions": PROMO_YELLOW, "interaction": "#d5d9e0"}.get(g, colors.get(g, INK_2))
        fig.add_scatter(x=weekly.index, y=weekly[g], name=name, mode="lines", stackgroup="one",
                        line=dict(width=0.5, color=color), fillcolor=color,
                        hovertemplate=f"{name}<br>week of %{{x|%d %b %Y}}: $%{{y:,.0f}}<extra></extra>")
    fig.update_layout(hovermode="x unified", legend_traceorder="reversed")
    fig.update_yaxes(rangemode="tozero", tickprefix="$", tickformat="~s")
    _add_events(fig, events, weekly.index)
    return _style(fig, "", "", height=360, top=30)


def _add_events(fig, events, weeks):
    """Mark events on a weekly chart: kind "test" = a shaded band (lift test), anything else = a dotted
    line at the start. Events outside the weeks shown are skipped."""
    if not len(weeks):
        return
    shown = (weeks.min(), weeks.max() + pd.Timedelta(days=6))
    for i, e in enumerate(events or []):
        start, end = pd.Timestamp(e["start"]), pd.Timestamp(e.get("end", e["start"]))
        if end < shown[0] or start > shown[1]:
            continue                                            # outside the weeks on the chart
        y = 1.0 if i % 2 == 0 else 0.92                          # alternate heights so neighbouring labels don't collide
        if e.get("kind") == "test":
            fig.add_vrect(x0=start, x1=end, fillcolor=INK_2, opacity=0.08, line_width=0, layer="below")
        else:
            fig.add_vline(x=start, line=dict(color=INK_2, width=1, dash="dot"))
        fig.add_annotation(x=start, y=y, yref="paper", text=e["label"], showarrow=False, xanchor="left",
                           font=dict(size=11, color=INK_2))


# ---------------------------------------------------------------
# Channel detail charts (dashboard "Channel detail" page, 2026-12-17)
# ---------------------------------------------------------------
def channel_spend_chart(ads, color, events=None):
    """Weekly spend of ONE channel (complete Monday-Sunday weeks), with its lift tests shaded.
    Weeks at zero are shown as zero, so pauses are visible."""
    d = _full_weeks(ads)
    weekly = d.groupby("week")["spend"].sum()
    fig = go.Figure()
    fig.add_bar(x=weekly.index, y=weekly.values, name="Weekly spend", marker_color=color, marker_line_width=0,
                hovertemplate="Week of %{x|%d %b %Y}<br>spend $%{y:,.0f}<extra></extra>")
    fig.update_layout(bargap=0.15, showlegend=False)
    fig.update_yaxes(rangemode="tozero", tickprefix="$", tickformat="~s")
    _add_events(fig, events, weekly.index)
    return _style(fig, "", "", height=300, top=30)


def channel_credit_chart(decomposition, campaign, names=None, money=True):
    """What ONE channel brought in, week by week, according to each model (one line per model).
    Daily models are summed to complete Monday-Sunday weeks; weekly models are already weekly."""
    fig = go.Figure()
    unit = "$%{y:,.0f}" if money else "%{y:,.0f}"
    for model, g in decomposition[decomposition["component"] == campaign].groupby("model", sort=False):
        weekly = _full_weeks(g).groupby("week")["contribution"].sum()
        fig.add_scatter(x=weekly.index, y=weekly.values, mode="lines", name=_name(model, names),
                        line=dict(color=_color(model), width=2),
                        hovertemplate=f"{_name(model, names)}<br>week of %{{x|%d %b %Y}}: {unit}<extra></extra>")
    fig.update_yaxes(rangemode="tozero", tickprefix="$" if money else "", tickformat="~s")
    return _style(fig, "", "", height=300, top=30)


def channel_curve_chart(curves, today, names=None, result_name="revenue", money=True, step=0.10):
    """ONE channel's response curve per model (with its 90% band where the model has one): daily result
    at each level of daily spend. A dotted line marks today's spend ("you are here") and a light band
    the +/- `step` change that the advice and the careful budget planner consider."""
    fig = go.Figure()
    if today and today > 0:
        fig.add_vrect(x0=today * (1 - step), x1=today * (1 + step), fillcolor=INK_2, opacity=0.08, line_width=0,
                      layer="below")
        fig.add_vline(x=today, line=dict(color=INK_2, width=1.5, dash="dot"))
        fig.add_annotation(x=today, y=1.0, yref="paper", text=f"you are here (${today:,.0f}/day)", showarrow=False,
                           xanchor="left", font=dict(size=11, color=INK_2))
    unit = "$%{y:,.0f}" if money else "%{y:,.1f}"
    for model, g in curves.groupby("model", sort=False):
        g = g.sort_values("spend")
        if {"contribution_low", "contribution_high"} <= set(g.columns) and g["contribution_low"].notna().any():
            fig.add_scatter(x=np.r_[g["spend"], g["spend"][::-1]], y=np.r_[g["contribution_high"], g["contribution_low"][::-1]],
                            fill="toself", fillcolor=_color(model), opacity=0.12, line=dict(width=0),
                            hoverinfo="skip", showlegend=False, legendgroup=model)
        fig.add_scatter(x=g["spend"], y=g["contribution"], mode="lines", name=_name(model, names), legendgroup=model,
                        line=dict(color=_color(model), width=2),
                        hovertemplate=f"{_name(model, names)}<br>$%{{x:,.0f}} a day brings {unit} of {result_name}<extra></extra>")
    fig.update_xaxes(title="daily spend", tickprefix="$", tickformat="~s", rangemode="tozero")
    fig.update_yaxes(title=f"daily {result_name} caused", tickprefix="$" if money else "", tickformat="~s",
                     rangemode="tozero")
    return _style(fig, "", "", height=360, top=30)


def plan_chart(campaigns, current, planned, planned_name="Recommended", per="a month"):
    """Current vs planned spend per campaign: two thin horizontal bars per campaign."""
    fig = go.Figure()
    for name, values, color in (("Today", current, "#a9b0bb"), (planned_name, planned, "#257de0")):
        fig.add_bar(y=campaigns, x=values, name=name, orientation="h", marker_color=color,
                    marker_line=dict(color="white", width=2),
                    hovertemplate=f"%{{y}}<br>{name}: $%{{x:,.0f}} {per}<extra></extra>")
    fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.08)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(tickprefix="$", tickformat="~s", rangemode="tozero")
    return _style(fig, "", "", height=max(260, 46 * len(campaigns) + 60), top=30)


# ---------------------------------------------------------------
# Experiments chart (dashboard "Experiments" page, 2026-12-17)
# ---------------------------------------------------------------
def experiments_chart(check, models, names=None, break_even=1.0, money=True):
    """Each lift test (one row each): the test's own result with its 90% range (ink), next to each model's
    figure for the same yardstick (dots in the model's colour; hollow = the model learned from this test).
    check: compare.experiment_check() rows, with test_range "lo-hi"."""
    fig = go.Figure()
    labels = [f"{r['test']} · {str(r['campaign']).replace('_', ' ')}" for _, r in check.iterrows()]
    ypos = {lab: i for i, lab in enumerate(labels)}
    unit = "$%{x:.2f}" if money else "%{x:.3f}"
    if money:
        fig.add_vline(x=break_even, line=dict(color=AXIS, width=1.5, dash="dash"),
                      annotation_text=f"break-even ${break_even:.2f}", annotation_position="top right",
                      annotation_font_color=INK_2)
    lo_hi = check["test_range"].str.split("-", expand=True).astype(float)
    fig.add_scatter(x=check["test_roi"], y=[ypos[l] for l in labels], mode="markers", name="The test",
                    marker=dict(symbol="diamond", size=12, color=INK, line=dict(color="white", width=2)),
                    error_x=dict(type="data", symmetric=False, array=lo_hi[1] - check["test_roi"],
                                 arrayminus=check["test_roi"] - lo_hi[0], color=INK, thickness=2, width=0),
                    text=labels, customdata=np.c_[lo_hi[0], lo_hi[1]],
                    hovertemplate=f"<b>%{{text}}</b><br>test: {unit} (90% range %{{customdata[0]:.2f}}–%{{customdata[1]:.2f}})<extra></extra>")
    offsets = np.linspace(-0.22, 0.22, len(models)) if len(models) > 1 else [0.0]
    for off, m in zip(offsets, models):
        if f"{m}_roi" not in check:
            continue
        learned = check[f"{m}_says"].astype(str).str.startswith("used to calibrate")
        fig.add_scatter(x=check[f"{m}_roi"], y=[ypos[l] + off for l in labels], mode="markers", name=_name(m, names),
                        marker=dict(size=10, color=[ "white" if x else _color(m) for x in learned],
                                    line=dict(color=_color(m), width=2)),
                        text=[l + (" (learned from this test)" if x else "") for l, x in zip(labels, learned)],
                        hovertemplate=f"<b>%{{text}}</b><br>{_name(m, names)}: {unit}<extra></extra>")
    fig.update_yaxes(tickvals=list(ypos.values()), ticktext=labels, autorange="reversed", showgrid=False,
                     range=[len(labels) - 0.5, -0.5])
    fig.update_xaxes(title="back per $1" if money else "orders per $1", tickprefix="$" if money else "", rangemode="tozero")
    return _style(fig, "", "", height=max(220, 90 * len(labels) + 120), top=30)


def change_bridge_chart(labels, changes, before, after, before_label, after_label, up_color, down_color, total_color,
                        money=True):
    """Source of change (2026-12-23): from the comparison period's total to this period's, one bar per driver.
    Rises and falls carry a +/- label as well as colour (never colour alone)."""
    fmt = (lambda v: ("+" if v >= 0 else "−") + f"${abs(v) / 1e3:,.0f}K") if money else \
          (lambda v: ("+" if v >= 0 else "−") + f"{abs(v):,.0f}")
    total = (lambda v: f"${v / 1e6:,.2f}M" if v >= 1e6 else f"${v / 1e3:,.0f}K") if money else (lambda v: f"{v:,.0f}")
    fig = go.Figure(go.Waterfall(
        x=[before_label] + list(labels) + [after_label],
        measure=["absolute"] + ["relative"] * len(changes) + ["total"],
        y=[before] + list(changes) + [after],
        text=[total(before)] + [fmt(v) for v in changes] + [total(after)], textposition="outside",
        increasing=dict(marker=dict(color=up_color)), decreasing=dict(marker=dict(color=down_color)),
        totals=dict(marker=dict(color=total_color)), connector=dict(line=dict(color=INK_2, width=1)),
        hovertemplate="%{x}: %{text}<extra></extra>"))
    low = min(before, after, *(before + np.cumsum(changes)))
    high = max(before, after, *(before + np.cumsum(changes)))
    pad = (high - low) * 0.25 or abs(high) * 0.05
    fig.update_yaxes(range=[max(0, low - pad), high + pad], tickformat="$.3~s" if money else ".3~s")   # $9.5M, not $9,500,000
    fig.update_xaxes(showgrid=False, tickangle=-30)
    fig.update_layout(showlegend=False, bargap=0.3)
    return _style(fig, "", "", 460, top=30)
