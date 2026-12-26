"""
overview.py: the dashboard's home page, "Overview" (redesign 2026-12-16).

One screen a marketing lead can read in a minute, like the home page of an MMM product:
  - (2026-12-22, the executive summary) what to do now, what would make us surer, can we trust this;
    everything below sits behind "Show the detail" (open by default for the Analyst role)
  - headline numbers: ad spend and revenue per month, the share of revenue the ads drove and the
    return per $1 (both as the range across the models: no model is picked as "best")
  - where the revenue came from, week by week (baseline, promotions, each ad platform), for one model
  - the return per $1 for each channel, with every model's range
  - every channel in one table, with the plain advice from the What to do page

Reads saved tables only (ads_daily, site_daily, model_*, channel_advice). Light.
"""

import html

import pandas as pd
import streamlit as st

from src.app import style
from src.app.about import is_sample
from src.app.what_to_do import _read
from src.core.profiles import break_even, choose_target, client_settings
from src.core.tables import data_version, load_table
from src.visuals import charts

DAYS_PER_MONTH = 30.4
MAIN_MODELS = ["meridian_mmm", "pymc_mmm", "ridge", "regression"]   # the models that count (the twins without a lift test are checks)
# The period picker. No "last 4 weeks": a marketing mix model's split of a single month is too noisy to show.
PERIODS = {"Last quarter": 91, "Last 6 months": 182, "Last 12 months": 364, "All data": None}
PREVIOUS = {"Last quarter": "previous quarter", "Last 6 months": "previous 6 months", "Last 12 months": "previous 12 months"}


def _current_models(client, target):
    fit = _read(client, "model_fit", target)
    if fit.empty:
        return []
    fit = fit[fit["data_version"].astype(str) == data_version(client)]
    return [m for m in MAIN_MODELS if m in set(fit["model"])]


def _range(values, fmt):
    lo, hi = min(values), max(values)
    return fmt(lo) if abs(hi - lo) < 1e-9 else f"{fmt(lo)} – {fmt(hi)}"


def _change(now, before, label):
    """'+4.2% vs previous quarter', or None when there is no earlier period to compare with."""
    if before is None or not before:
        return None
    return f"{now / before - 1:+.1%} vs {label}"


def _test_cell(t):
    """'$3.44 · 2 models below' for a channel with a holdout test, '–' otherwise."""
    if not t:
        return "–"
    judged = [s for s in t["sides"].values() if s != "learned"]
    below, above = judged.count("below"), judged.count("above")
    note = ", ".join(f"{n} model{'s' if n > 1 else ''} {w}" for n, w in ((below, "below"), (above, "above")) if n)
    return f"${t['roi']:.2f} · " + (note or "models in line")


def _chart_events(client, target, start):
    """Markers for the weekly chart: lift tests on this target (shaded), and special promotions or one-off
    events (a dotted line). A promotion counts as special when its name comes round at most once a year
    (e.g. Black Friday), so the regular sales, already shown in yellow, don't clutter the chart."""
    events = []
    try:
        tests = load_table(client, "lift_tests")
        for _, t in tests[tests["target"] == target].iterrows():
            events.append({"start": t["start_date"], "end": t["end_date"], "kind": "test",
                           "label": f"Lift test: {style.campaign_name(t['campaign'])}"})
    except FileNotFoundError:
        pass
    try:
        ev = load_table(client, "marketing_events").sort_values("date")
    except FileNotFoundError:
        return events
    years = max(((ev["date"].max() - ev["date"].min()).days + 1) / 365, 1)
    for name, g in ev.groupby("name"):
        runs = (g["date"].diff().dt.days.fillna(99) > 3).cumsum()        # separate runs of the same event
        if g["event_type"].iloc[0] != "one_off" and runs.nunique() > years + 1:          # +1: a part-run at either end of the data
            continue                                                     # a regular sale, not a special one
        for _, run in g.groupby(runs):
            if run["date"].min() >= start - pd.Timedelta(days=6):
                events.append({"start": run["date"].min(), "kind": "event", "label": name})
    return events


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Overview", "What your marketing is driving, and where to look next.", client)
    if is_sample(client) and style.read_only():         # a stranger's first screen (marketing review 2026-12-25 #1)
        st.markdown('<div style="border:1px solid rgba(128,128,128,.25);border-radius:8px;padding:.6rem .9rem;'
                    'margin:0 0 .8rem 0"><b>TrueMix</b> compares four marketing mix models (including Google Meridian '
                    'and PyMC-Marketing), shows how sure each answer is, and checks them against lift tests. This demo '
                    'runs on a made-up shop with a known answer key (' + style.linked("About this demo", "about")
                    + ').<br><span class="cp-card-sub">' + style.project_links() + "</span></div>",
                    unsafe_allow_html=True)
    elif is_sample(client):
        st.markdown('<p class="cp-card-sub">Sample data from a made-up shop, with a known answer key: '
                    + style.linked("About this demo", "about") + "</p>", unsafe_allow_html=True)
    elif client_settings(client).get("source"):        # outside data: say where it came from (and its licence)
        st.markdown('<p class="cp-card-sub">Real data, no answer key: nobody knows the true returns, so read the '
                    "ranges and the models' disagreement, not single numbers. Source: "
                    + html.escape(client_settings(client)["source"]) + "</p>", unsafe_allow_html=True)
    models = _current_models(client, target)
    if not models:
        st.info("No up-to-date model results yet. Put your latest exports in the data folder and run the refresh "
                f"(python -m src.refresh {client}), or ask your analytics team.", icon=":material/hourglass_empty:")
        return

    ads = load_table(client, "ads_daily")
    site = load_table(client, "site_daily")
    platform_of = ads.groupby("campaign")["platform"].first().to_dict()
    money = info["is_money"]
    period = st.segmented_control("Period", list(PERIODS), default="Last 12 months", key="overview_period",
                                  label_visibility="collapsed") or "Last 12 months"
    end = ads["date"].max()
    days = PERIODS[period] or (end - ads["date"].min()).days + 1
    start = end - pd.Timedelta(days=days - 1)
    before = (start - pd.Timedelta(days=days), start - pd.Timedelta(days=1))
    has_before = PERIODS[period] is not None and before[0] >= ads["date"].min()

    def per_month(table, column, a, b):
        rows = table[(table["date"] >= a) & (table["date"] <= b)]
        return rows[column].sum() / ((b - a).days + 1) * DAYS_PER_MONTH

    spend_month = per_month(ads, "spend", start, end)
    result_month = per_month(site, info["column"], start, end)
    spend_before = per_month(ads, "spend", *before) if has_before else None
    result_before = per_month(site, info["column"], *before) if has_before else None

    decomposition = _read(client, "model_decomposition", target)
    decomposition = decomposition[decomposition["model"].isin(models)]
    in_period = decomposition[decomposition["date"] >= start - pd.Timedelta(days=6)]   # weekly models: week starts
    spend_period = ads.loc[ads["date"] >= start, "spend"].sum()
    shares, returns = [], []
    for m, g in in_period.groupby("model"):
        totals = g[g["date"] <= end].groupby("component")["contribution"].sum()
        ads_part = totals[[c for c in totals.index if c in platform_of]].sum()
        shares.append(ads_part / totals.sum())
        returns.append(ads_part / spend_period)

    # --- Headline numbers ----------------------------------------------------
    cols = st.columns(4)
    label = PREVIOUS.get(period, "")
    cols[0].metric("Ad spend per month", style.money(spend_month), _change(spend_month, spend_before, label),
                   delta_color="off", help=f"Average month in the period ({period.lower()}).")
    cols[1].metric(f"{info['result_name'].capitalize()} per month",
                   style.money(result_month) if money else f"{result_month:,.0f}",
                   _change(result_month, result_before, label),
                   help="Measured on your site, not the platforms' claims.")
    cols[2].metric("Share driven by ads", _range(shares, lambda v: f"{v:.0%}"),
                   help="The rest is the baseline (people who'd buy anyway) and promotions. Range across the models.")
    if money:
        be_now = break_even(client, target)["value"] or 1.0
        cols[3].metric("Return per $1 of ads", _range(returns, lambda v: f"${v:.2f}"),
                       f"Break-even ${be_now:.2f}", delta_color="off", delta_arrow="off",
                       help="Revenue the ads caused for each $1 spent in the period. Range across the models. Below "
                            "the break-even, the ads as a whole don't pay for the products' costs.")
    else:
        cols[3].metric("Ad spend per order", _range([1 / r for r in returns if r > 0], lambda v: f"${v:,.0f}"),
                       help="Ad spend per extra order the ads caused. Range across the models.")

    # --- Executive summary (2026-12-22): what to do, what would settle it, can we trust this ----------
    advice = _read(client, "channel_advice", target)
    if money and returns:
        st.markdown(pays_back_line(client, target, returns), unsafe_allow_html=True)
    st.markdown('<p class="cp-card-sub" style="margin:-.4rem 0 .8rem 0">'
                + style.linked(f"Why did {info['result_name']} change? See it driver by driver", "source-of-change")
                + "</p>", unsafe_allow_html=True)
    monthly = ads[ads["date"] >= start].groupby("campaign")["spend"].sum() / days * DAYS_PER_MONTH
    summary(client, target, info, models, advice, _read(client, "trust_actions", target), monthly)

    with st.expander("Show the detail: where the " + info["result_name"] + " came from, return per channel, every channel",
                     expanded=style.role() == "Analyst", icon=":material/table_chart:"):
        _detail(client, target, info, models, ads, platform_of, start, days, period, advice)


def _plural(n, word, many=None):
    return f"{n} {word if n == 1 else (many or word + 's')}"


def pays_back_line(client, target, returns):
    """One sentence above the cards (marketing review 2026-12-23 #4): do the ads as a whole pay for themselves?
    From the range across the models of the period's return per $1, against the break-even."""
    be = break_even(client, target)
    lo, hi = min(returns), max(returns)
    mid = (lo + hi) / 2
    value = be["value"] or 1.0
    if not be["margin"]:                                # no margin: whether it pays is unknown (review 2026-12-25 #3)
        text = (f"The ads bring back ${lo:.2f} to ${hi:.2f} in sales per $1. Whether that "
                "pays depends on your profit margin (at 50% you'd need $2.00 back): ")
        return (f'<p style="margin:.2rem 0 .8rem 0">{style.pill("unknown")} {html.escape(text)}'
                + style.linked("set your margin", "settings") + ".</p>")
    if lo >= value:
        status, says = "pass", "pay for themselves on the first purchase"
    elif mid >= value:
        status, says = "warn", "probably pay for themselves on the first purchase, but not certainly"
    elif hi >= value:
        status, says = "warn", "probably don't pay for themselves on the first purchase"
    else:
        status, says = "fail", "don't pay for themselves on the first purchase"
    basis = (f"At your {be['margin']:.0%} profit margin" if be["margin"] else
             "Ignoring product costs (no profit margin set yet)")
    text = (f"{basis}, the ads as a whole {says} (${lo:.2f} to ${hi:.2f} back per $1, break-even ${value:.2f}).")
    if status != "pass":
        text += " Repeat purchases aren't counted: "
        tail = style.linked("set the value of a new customer", "settings") + " to see the longer view."
    else:
        tail = ""
    return (f'<p style="margin:.2rem 0 .8rem 0">{style.pill(status)} {html.escape(text)}{tail}</p>')


def summary(client, target, info, models, advice, actions, monthly):
    """Three cards an executive reads in a minute. Built from the saved advice, test plan, readiness and fit only.
    monthly: each campaign's ad spend per month in the chosen period (for the dollars behind a move)."""
    money = info["is_money"]
    names = advice["campaign"].tolist() if len(advice) else []
    left, middle, right = st.columns(3)
    with left, style.card("exec_do", "What to do now",
                          help="One answer per channel, from the What to do page. A move is suggested only where every "
                               "model is sure of its direction; at most 10% at a time."):
        st.markdown(_do_now(client, target, models, advice, monthly, money), unsafe_allow_html=True)
        st.markdown(style.linked("See why, channel by channel", "what-to-do"), unsafe_allow_html=True)
    with middle, style.card("exec_next", "What would make us surer",
                            help="The test that would settle the most, from the test plan (ranked by how much spend it "
                                 "covers and how unsure the models are)."):
        from src.planning.test_planner import data_too_old, plan as test_plan
        plan = test_plan(client, target, save=False)      # live, so the dates match Experiments (review 2026-12-25 #5)
        plan = plan[plan["test"] != "none"].sort_values("rank") if len(plan) else plan
        if len(plan):
            st.markdown(_next_test(plan.iloc[0], advice, money,
                                   None if is_sample(client) else data_too_old(client)))  # the sample is a fixed snapshot)
        elif len(actions):
            a = actions.sort_values("rank").iloc[0]
            st.markdown(f"**{html.escape(style.clean_names(a['action'], names))}**")
            st.markdown(f'<p class="cp-card-sub">{html.escape(style.clean_names(a["why"], names))}</p>',
                        unsafe_allow_html=True)
        else:
            st.markdown("Nothing urgent: no test would change the answers much.")
        st.markdown(style.linked("See the test plan", "experiments"), unsafe_allow_html=True)
    with right, style.card("exec_trust", "Can we trust this?",
                           help="Data: the checks before any model runs. Predictions: each model's miss on recent weeks it "
                                "never saw. Agreement: where the models agree, and where they don't."):
        st.markdown(style.grouped_list(_trust_rows(client, target, models, advice, money), stacked=True), unsafe_allow_html=True)
        st.markdown(style.linked("See how accurate the models are", "accuracy"), unsafe_allow_html=True)


def _do_now(client, target, models, advice, monthly, money):
    """Each advice group with its share of spend, its channels and, for a move, the dollars it is about (review #5);
    a trim channel whose own lift test says it pays overall gets one line saying so (review #2)."""
    if not len(advice):
        return "No advice yet: run the refresh."
    try:
        from src.app.evidence import holdout_tests
        tests = holdout_tests(client, target, models)
    except Exception:
        tests = {}
    value = (break_even(client, target)["value"] or 1.0) if money else None
    out = []
    for v in ("grow", "trim", "wait", "keep", "paused"):
        g = advice[advice["verdict"] == v]
        if not len(g):
            continue
        extra = ""
        if v in ("grow", "trim"):
            dollars = 0.10 * monthly.reindex(g["campaign"]).fillna(0).sum()
            extra = (f'<br><span class="cp-card-sub">Up to 10% each: about {style.money(dollars)} a month could '
                     f'{"go to" if v == "grow" else "come off"} {_plural(len(g), "channel")}.</span>')
        notes = ""
        if v == "trim" and money:
            for c in g["campaign"]:
                t = tests.get(c)
                if t and t["roi"] >= value:
                    notes += (f'<br><span class="cp-card-sub">{html.escape(style.campaign_name(c))}: your lift test '
                              f'says it pays overall (${t["roi"]:.2f} per $1); only the extra spend doesn\'t.</span>')
        out.append(f'<p style="margin:0 0 .9rem 0">{style.verdict_pill(v)} '
                   f'<span class="cp-card-sub">{_plural(len(g), "channel")} · {g["spend_share"].sum():.0%} of ad spend</span><br>'
                   f'<b>{html.escape(", ".join(style.campaign_name(c) for c in g["campaign"]))}</b>{extra}{notes}</p>')
    return "".join(out)


def _next_test(t, advice, money, old=None):
    """The top test in the plan, said as what's unsure and what the test would tell you (review #2, #12)."""
    name = style.campaign_name(t["campaign"])
    fmt = (lambda x: f"${x:.2f}") if money else (lambda x: f"{x:.3f}")
    verdict = advice.set_index("campaign")["verdict"].get(t["campaign"]) if len(advice) else None
    agree = {"trim": "The models agree extra money there is below break-even, but",
             "grow": "The models agree extra money there pays back, but"}.get(verdict, "The models")
    now = f"{fmt(t['now_low'])} to {fmt(t['now_high'])} per $1 across the models' ranges"
    if t["test"] == "holdout":
        lines = [f"**{name}.** {agree} {'not on' if verdict in ('trim', 'grow') else 'disagree on'} what the channel "
                 f"earns overall ({now}). A {int(t['weeks'])}-week holdout would tell you whether it pays for itself "
                 "at all."]
    elif t["test"] == "budget_test":
        lines = [f"**{name}.** The models can't say whether the next $1 there pays back ({now}). A "
                 f"{int(t['weeks'])}-week budget test would settle it."]
    else:
        lines = [f"**{name}.** Make the advised move and hold it for {int(t['weeks'])} weeks: that measures what the "
                 f"next $1 there really brings back ({now} today)."]
    when = f"{pd.Timestamp(t['start_date']).day} {pd.Timestamp(t['start_date']):%b} to " \
           f"{pd.Timestamp(t['end_date']).day} {pd.Timestamp(t['end_date']):%b %Y}"
    lines.append(f"When: your data end {old.day} {old:%b %Y}; refresh them before scheduling a test." if old is not None
                 else f"When: {when}.")
    if money and pd.notna(t.get("sales_change_mid")):
        lo, hi = sorted([t["sales_change_low"], t["sales_change_high"]], key=abs)
        word = "lower" if t["sales_change_mid"] < 0 else "higher"
        lines.append(f"Sales {word} by about {style.money(abs(t['sales_change_mid']))} while it runs "
                     f"({style.money(abs(lo))} to {style.money(abs(hi))}).")
    if pd.notna(t.get("after_low")) and pd.notna(t.get("after_high")):
        lines.append(f"Afterwards PyMC-Marketing's range would be about {fmt(t['after_low'])} to {fmt(t['after_high'])}.")
    return "  \n".join(lines).replace("$", "\\$")


def _trust_rows(client, target, models, advice, money=True):
    rows = []
    ready = _read(client, "readiness", target)
    if len(ready):
        bad = ready[ready["status"] != "pass"]
        fails = bad[bad["status"] == "fail"]
        points = [_data_point(r) for _, r in bad[bad["status"] == "warn"].iterrows()]
        rows.append({"title": "Data", "status": "fail" if len(fails) else "warn" if points else "pass", "count": "",
                     "detail": (f"Not ready: {_plural(len(fails), 'problem')} to fix ("
                                + ", ".join(fails["check"].str.lower()) + ")") if len(fails) else
                               ("Ready; " + "; ".join(points)) if points else "Ready: every check passed"})
    try:
        from src.measurement.compare import simple_guess_holdout, weekly_holdout
        scores = weekly_holdout(client, target, models)["holdout_weekly_mape"].dropna()
        guess = simple_guess_holdout(client, target, models)
    except (FileNotFoundError, KeyError, ValueError):
        scores, guess = pd.Series(dtype=float), None
    if len(scores):
        beat = guess is None or scores.max() < guess["error"]
        rows.append({"title": "Predictions", "status": "pass" if beat else "warn", "count": "",
                     "detail": f"{_range(scores.tolist(), lambda v: f'{v:.1%}')} off on weeks the models never saw"
                               + (f" (a simple guess: {guess['error']:.1%})" if guess else "")})
    if len(advice):
        rows.append(_agreement(client, target, models, advice, money))
    return rows


def _data_point(r):
    """A readiness warning in a few plain words (review #8)."""
    n = int(r["rows"]) if r["rows"] else 0
    if r["check"] == "Spend barely varies":
        return (f"spend hardly changes week to week on {_plural(n, 'channel')}, so their answers lean more on "
                "assumptions")
    if r["check"] == "Promotions to confirm":
        return f"{_plural(n, 'week')} may be unrecorded promotions (your analytics team can confirm them)"
    if r["check"] == "Channels move together":
        return f"{_plural(n, 'pair')} of channels move together, so their effects are hard to tell apart"
    if r["check"] == "Short history":
        return "under a year of data, so seasons are partly guessed"
    if r["check"] == "Recent days left out":
        return f"{_plural(n, 'recent day')} left out until complete"
    return r["check"].lower()


def _agreement(client, target, models, advice, money):
    """What the models agree on, and what not (review #3): the next $1 (the advice) and the return so far."""
    wait = advice[advice["verdict"] == "wait"]
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)] if len(results) else results
    widest = None
    if len(results) and len(models) > 1:
        r = results[results["roi"] > 0].groupby("campaign")["roi"].agg(["min", "max"])
        r = r[r["min"] > 0]
        if len(r):
            c = (r["max"] / r["min"]).idxmax()
            widest = (c, r.loc[c, "min"], r.loc[c, "max"])
    fmt = (lambda x: f"${x:.2f}") if money else (lambda x: f"{x:.3f}")
    spread = widest is not None and widest[2] / widest[1] > 2
    if len(wait):
        first = ("Next $1: they clearly disagree on "
                 + ", ".join(style.campaign_name(c) for c in wait["campaign"]) + "; no money moves there yet.")
    else:
        first = "Next $1: no clear disagreement."
    second = (f" Return so far: they differ (widest: {style.campaign_name(widest[0])} "
              f"{fmt(widest[1])} to {fmt(widest[2])}), which is why we test." if spread else
              " Return so far: within 2x of each other." if widest else "")
    return {"title": "Agreement", "status": "warn" if len(wait) or spread else "pass", "count": "",
            "detail": first + second}


def _detail(client, target, info, models, ads, platform_of, start, days, period, advice):
    """The analyst's view under the summary: weekly split, return per channel, every channel in one table."""
    end = ads["date"].max()
    decomposition = _read(client, "model_decomposition", target)
    decomposition = decomposition[decomposition["model"].isin(models)]
    # --- Where the revenue came from -----------------------------------------
    with style.card("split", f"Where your {info['result_name']} came from",
                    help="Week by week. Grey is the baseline: what you'd sell with no ads and no sale. Yellow is "
                         "promotions. Shaded weeks are lift tests. Each model splits it its own way; pick one to compare."):
        pick = st.segmented_control("Model", models, default=models[0], format_func=style.model_name,
                                    label_visibility="collapsed", key="overview_model") or models[0]
        names = {k: style.platform_name(k) for k in set(platform_of.values())}
        shown = decomposition[(decomposition["model"] == pick) & (decomposition["date"] >= start - pd.Timedelta(days=6))]
        fig = charts.contribution_over_time(shown, platform_of, names, colors=style.platform_colors(),
                                            events=_chart_events(client, target, start))
        st.plotly_chart(style.style_figure(fig), width="stretch", theme=None)

    # --- Return per channel -----------------------------------------------------
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)].copy()
    results["campaign"] = results["campaign"].map(style.campaign_name)
    be = break_even(client, target)["value"] or 1.0
    with style.card("returns", "Return per $1, by channel",
                    help=f"All the {info['result_name']} each channel caused, divided by its spend, over all the data. "
                         "Dots are each model's estimate, lines its 90% range. Left of the dashed break-even line "
                         f"(${be:.2f}), a channel doesn't pay for itself."):
        fig = charts.roi_chart(results, "average", break_even=be, names=style.MODEL_NAMES)
        st.plotly_chart(style.style_figure(fig, height=400), width="stretch", theme=None)

    # --- Every channel in one table ------------------------------------------------
    with style.card("channels", "Your channels",
                    help=f"Spend is per month in the period ({period.lower()}). Returns are the range of the models' "
                         "estimates, over all the data. Lift test: what your experiment measured per $1, and how many "
                         "models are below or above it. Advice comes from the What to do page. Click a channel for its details."):
        rows = []
        recent_c = ads[ads["date"] >= start].groupby("campaign")["spend"].sum() / days * DAYS_PER_MONTH
        raw = _read(client, "model_results", target)
        raw = raw[raw["model"].isin(models)]
        verdicts = advice.set_index("campaign")["verdict"] if len(advice) else pd.Series(dtype=str)
        from src.app.evidence import holdout_tests
        tested = holdout_tests(client, target, models)
        for c, g in raw.groupby("campaign"):
            rows.append({"Channel": style.campaign_name(c), "Platform": style.platform_name(platform_of.get(c, "")),
                         "Spend per month": recent_c.get(c, 0.0),
                         "Share of spend": recent_c.get(c, 0.0) / recent_c.sum(),
                         "Return per $1": _range(g["roi"].tolist(), lambda v: f"${v:.2f}"),
                         "Next $1 brings back": _range(g["mroi"].tolist(), lambda v: f"${v:.2f}"),
                         "Lift test": _test_cell(tested.get(c)),
                         "Advice": style.VERDICT.get(verdicts.get(c, ""), ("–",))[0]})
        table = pd.DataFrame(rows).sort_values("Spend per month", ascending=False)
        table["Spend per month"] = table["Spend per month"].map(style.money)
        table["Share of spend"] = table["Share of spend"].map(lambda v: f"{v:.0%}")
        code = {v[0]: k for k, v in style.VERDICT.items()}
        raw_name = {style.campaign_name(c): c for c in raw["campaign"].unique()}
        if not tested:
            table = table.drop(columns="Lift test")
        st.markdown(style.table(table, right=("Spend per month", "Share of spend", "Return per $1", "Next $1 brings back"),
                                pills={"Advice": lambda v: style.verdict_pill(code[v]) if v in code else v,
                                       "Channel": lambda v: style.linked(v, style.channel_link(client, raw_name[v]))}),
                    unsafe_allow_html=True)
        st.caption("Compared: " + ", ".join(style.model_name(m) for m in models)
                   + ". Each range runs from the lowest to the highest model's middle answer (each model's own 90% range is on "
                   "the channel's page). No model is picked as \"best\": a good fit doesn't prove the returns are right.")
