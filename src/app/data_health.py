"""
data_health.py: the dashboard's "Data health" page.

Answers "can I trust the data the models will use?" before anyone looks at results:
  - the data-quality checks (All good / Needs a look / Needs fixes) and the open issues
  - weekly spend by platform and weekly revenue
  - date coverage per source (breaks in a bar = missing days)

It loads the raw exports with Data Ops' own code (load_data.py, checks.py), so it shows
exactly what the pipeline sees. A switch shows the data after your approved fixes (what
the models use, the default) or the raw exports. Light (pandas only): can run live.
"""

import pandas as pd
import streamlit as st

from src.app import style
from src.core.paths import client_paths, list_clients
from src.core.tables import load_table
from src.data_ops.checks import find_gaps, overall_status, run_checks
from src.data_ops.fixes import apply_all_fixes, load_rules, mark_kept
from src.data_ops.load_data import load_client
from src.visuals import charts

VIEWS = ["After your approved fixes", "Raw exports"]


def _stamp(client):
    """Changes whenever an export or a decision changes, so the cached data is refreshed."""
    paths = client_paths(client)
    files = sorted(paths["data"].glob("*.csv")) + [paths["rules"]]
    return tuple((f.name, f.stat().st_mtime) for f in files if f.exists())


@st.cache_data(show_spinner="Loading and checking the exports...")
def _load(client, after_fixes, stamp):
    tables, report = load_client(client)
    if after_fixes:
        rules = load_rules(client)
        fixed = apply_all_fixes(tables, rules)
        summary, issues = mark_kept(*run_checks(fixed, report), rules)       # kept issues are decided, not open
        return fixed, report, summary, issues
    summary, issues = run_checks(tables, report)
    issues = issues.assign(decision="open")
    return tables, report, summary.assign(kept=0), issues


def _coverage(tables):
    """One row per continuous stretch of days with data, per source; plus a summary table."""
    sources = {p: g["date"] for p, g in tables["ads_daily"].groupby("platform")}
    sources.update({p: g["date"] for p, g in tables["site_daily"].groupby("platform")})
    stretches, summary = [], []
    for source, dates in sources.items():
        dates = pd.Series(sorted(set(dates.dropna())))
        gaps = find_gaps(dates)
        edges = ([dates.min()] + [d for g in gaps for d in (g[0] - pd.Timedelta(days=1), g[1] + pd.Timedelta(days=1))]
                 + [dates.max()])
        stretches += [{"source": source, "start": a, "end": b} for a, b in zip(edges[::2], edges[1::2])]
        summary.append({"Source": source, "First day": dates.min().date(), "Last day": dates.max().date(),
                        "Days with data": len(dates), "Missing days": sum(g[2] for g in gaps)})
    return pd.DataFrame(stretches), pd.DataFrame(summary)


def _recolor(fig):
    """Use the light- or dark-mode step of each platform's colour."""
    pc = style.platform_colors()
    for trace in fig.data:
        key = trace.name if trace.name in pc else (trace.y[0] if trace.y is not None and len(trace.y) else None)
        if key in pc:
            trace.line.color = pc[key]
    return fig


def ready_card(client, ads, site, dq_summary=None, key="ready", incomplete=None, switch=False, questions=None):
    """'Ready to model?': the readiness gate (measurement/readiness.py) on the given tables. A fail here means the
    next run stops before any model, with the same message. Shared by Data health and the Run page.
    incomplete: the unfinished recent days (data_ops/recent.py); switch=True adds 'Use them anyway' (Run page).
    questions: the promotion_questions table (weeks to confirm); None = the saved one, if any."""
    from src.core.profiles import choose_target, client_settings, modelling_window
    from src.measurement.readiness import assess
    if ads is None or site is None or ads.dropna(subset=["date"]).empty or site.dropna(subset=["date"]).empty:
        return None
    target, info = choose_target(client)
    used = bool(client_settings(client).get("use_incomplete_days"))
    if questions is None:
        try:
            questions = load_table(client, "promotion_questions")
        except FileNotFoundError:
            pass
    table = assess(ads, site, info["column"], modelling_window(client), dq_summary,
                   info["result_name"] if info["result_name"] == "revenue" else info["result_name"] + "s",
                   incomplete, used, questions)
    fails, warns = (table["status"] == "fail").sum(), (table["status"] == "warn").sum()
    verdict = ("Not ready: the next run stops before any model" if fails else
               "Ready, with points to keep in mind" if warns else "Ready to model")
    with style.card(key, "Ready to model?", verdict,
                    help="Checked before any model runs, on the data exactly as the models would get it. A failed check "
                         "stops every model (its answers would be wrong, not just uncertain); a warning lets them run "
                         "but their answers deserve more caution."):
        st.markdown(style.grouped_list(ready_rows(table)), unsafe_allow_html=True)
        if switch and incomplete is not None and len(incomplete) and not style.read_only():
            on = st.toggle("Use the unfinished recent days anyway", value=used, key=f"use_incomplete_{client}",
                           help="Off (recommended): the models stop the day before them, so a half-counted day "
                                "can't look like a drop in sales. They're used automatically once a newer export "
                                "completes them.")
            if on != used:
                save_use_incomplete(client, on)
                st.rerun()
    return table


def ready_rows(table):
    """Flagged checks first, each with its rows and fix; the passes folded into one line (marketing review
    2026-12-23 #10: a wall of green hid the two points that matter)."""
    flagged = table[table["status"] != "pass"].sort_values("status", key=lambda s: s.map({"fail": 0, "warn": 1}))
    rows = [{"title": r["check"], "detail": r["example"] + ". Fix: " + r["fix"], "status": r["status"],
             "count": int(r["rows"]) if r["rows"] else ""} for _, r in flagged.iterrows()]
    passed = table[table["status"] == "pass"]
    if len(passed):
        rows.append({"title": f"{len(passed)} check{'s' if len(passed) != 1 else ''} passed", "status": "pass",
                     "count": "", "detail": "; ".join(passed["what_it_checks"])})
    return rows


def save_use_incomplete(client, on):
    """settings.json -> "use_incomplete_days" (only written when on). Part of the data fingerprint, so the models
    re-run at the next refresh."""
    import json
    from src.core.paths import client_paths
    from src.core.profiles import client_settings
    settings = client_settings(client)
    if on:
        settings["use_incomplete_days"] = True
    else:
        settings.pop("use_incomplete_days", None)
    (client_paths(client)["root"] / "settings.json").write_text(json.dumps(settings, indent=2))


def page():
    client = style.client_picker()
    style.header("Data health", "Can the models trust this data?", client)

    view = st.segmented_control("Show", VIEWS, default=VIEWS[0], label_visibility="collapsed") or VIEWS[0]
    tables, report, summary, issues = _load(client, view == VIEWS[0], _stamp(client))
    ads, site = tables["ads_daily"], tables["site_daily"]
    status = overall_status(summary)
    kept = issues[issues["decision"] == "kept"]
    issues = issues[issues["decision"] == "open"]

    # --- Headline tiles ---------------------------------------------------
    cols = st.columns(4)
    cols[0].metric("Data status", style.STATUS[status][0],
                   help="The quality checks on your files (duplicates, gaps, odd values), for the view chosen above. "
                        "'Ready to model?' below is a separate check of the data exactly as the models would get it.")
    cols[1].metric("Open issues", len(issues),
                   help=(f"{len(kept)} more reviewed and kept as is (a person's call, e.g. a real budget push): "
                         "see Data preparation." if len(kept) else None))
    cols[2].metric("Files recognised", f"{(report['status'] == 'loaded').sum()} of {len(report)}")
    cols[3].metric("Days of ad data", f"{ads['date'].nunique():,}" if len(ads) else "none",
                   help=f"{ads['date'].min():%d %b %Y} to {ads['date'].max():%d %b %Y}" if len(ads) else None)

    # --- Quality checks -----------------------------------------------------
    with style.card("checks", "Quality checks",
                    f"{len(summary)} checks run on every refresh. "
                    + ("These are the raw exports, before your fixes." if view == VIEWS[1]
                       else "This is the data the models use.")):
        st.markdown(style.grouped_list([{"title": r["check"],
                                         "detail": r["what_it_checks"] + (f" · {int(r['kept'])} reviewed and kept as is"
                                                                          if r.get("kept") else ""),
                                         "status": r["status"], "count": r["issues"] or ""}
                                        for _, r in summary.iterrows()]), unsafe_allow_html=True)
        if len(issues):
            with st.expander(f"See the {len(issues)} open issue{'s' if len(issues) > 1 else ''}"):
                shown = issues.assign(date=pd.to_datetime(issues["date"]).dt.strftime("%d %b %Y"))
                st.dataframe(shown[["check", "platform", "campaign", "date", "detail"]], hide_index=True,
                             width="stretch")
                st.caption("To fix or keep an issue, run the refresh: python -m src.data_ops.pipeline")

    if view == VIEWS[0]:
        ready_card(client, ads, site, summary, incomplete=tables.get("incomplete_days"))

    # --- Trends ---------------------------------------------------------------
    left, right = st.columns(2)
    with left, style.card("spend", "Weekly ad spend by platform", help="Jumps or drops: data errors, budget tests or pauses?"):
        fig = charts.weekly_trend_chart(ads.assign(platform=ads["platform"].map(style.platform_name)), "spend", "platform")
        st.plotly_chart(_recolor(style.style_figure(fig, 300)), width="stretch", theme=None)
    with right, style.card("revenue", "Weekly revenue", help="The target the models explain (from GA4, not the ad platforms)."):
        fig = charts.weekly_trend_chart(site, "revenue")
        fig.data[0].line.color = style.colors()["blue"]
        st.plotly_chart(style.style_figure(fig, 300), width="stretch", theme=None)

    # --- Coverage -------------------------------------------------------------
    stretches, coverage = _coverage(tables)
    stretches["source"] = stretches["source"].map(style.platform_name)
    coverage["Source"] = coverage["Source"].map(style.platform_name)
    with style.card("coverage", "Date coverage", help="Each bar runs from the first to the last day of data. "
                    "A break is a run of missing days. Weekly charts count complete weeks only."):
        fig = charts.coverage_chart(stretches)
        st.plotly_chart(_recolor(style.style_figure(fig, 60 + 44 * stretches["source"].nunique())),
                        width="stretch", theme=None)
        st.dataframe(coverage, hide_index=True, width="stretch")
        extras = [f"{len(t)} {label}" for t, label in [(tables["marketing_events"], "promotion days"),
                                                     (tables["lift_tests"], "lift tests")] if len(t)]
        st.caption("Optional inputs found: " + (", ".join(extras) if extras else "none (no promotions or lift tests)."))
