"""
preparation.py: the dashboard's "Data preparation" page (2026-12-17): how your data was prepared.

Shows the first half of TrueMix's flow, which otherwise only happens on the command line (the refresh):
  1. the files received, which platform each was recognised as and how, and how its columns were mapped
  2. every issue the checks found in the raw files, the fix TrueMix suggested, and what was decided:
     fixed automatically (clear errors only), approved by a person, kept as is, or still waiting
  3. what the models receive: the standard tables

Read-only: you can look but not change anything here. Decisions are made in the refresh
(python -m src.refresh) on your own PC; an in-app review comes in Phase 2.
Uses Data Ops' own code (load_data, checks, fixes) so it shows exactly what the pipeline does. Light.
"""

import html

import pandas as pd
import streamlit as st

from src.app import style
from src.core.paths import client_paths
from src.data_ops.fixes import fix_history
from src.data_ops import pulls
from src.data_ops.load_data import detect_platform, load_client, load_mappings

DECISION = {"auto": ("Fixed automatically", "green", "✓"), "approved": ("Fixed: approved by a person", "green", "✓"),
            "rejected": ("Kept as is: a person's call", "text2", "●"), "waiting": ("Waiting for a decision", "orange", "!")}
KIND = {"ads": "Ad platform", "site": "Site analytics (the sales the models explain)", "events": "Promotions calendar",
        "lift_tests": "Lift tests"}
STANDARD = {"ads_daily": "Ad spend and results, per day and campaign", "site_daily": "Site sales, per day",
            "marketing_events": "Promotions and one-off events", "lift_tests": "Lift tests"}


def _stamp(client):
    paths = client_paths(client)
    files = sorted(paths["data"].glob("*.csv")) + [paths["rules"], paths["data"] / pulls.REGISTER]
    return tuple((f.name, f.stat().st_mtime) for f in files if f.exists())


@st.cache_data(show_spinner="Reading the exports...")
def _load(client, stamp):
    tables, report = load_client(client)
    return tables, report, fix_history(client)


HOW_PULLED = {"file": "in the file", "user": "entered", "name": "file name", "first_seen": "first seen"}


def _pulled(f):
    """When the export was pulled, and how TrueMix knows (pulls.py)."""
    status = str(f.get("status", ""))
    if status.startswith("skipped: same content"):
        return "Not loaded: " + status.removeprefix("skipped: ")
    if status != "loaded" or pd.isna(f.get("pulled_at")):
        return "–"
    return f"{pulls.to_local(f['pulled_at']):%d %b %Y} ({HOW_PULLED.get(f['pulled_from'], f['pulled_from'])})"


def _money(f):
    """Units and currency (data_ops/units.py): what was divided, what was converted, and what couldn't be."""
    text = lambda col: "" if pd.isna(f.get(col)) else str(f.get(col) or "")
    parts = [p for p in (text("currency"), text("units")) if p]
    if text("currency_problems"):
        parts.append("NOT converted: " + text("currency_problems"))
    if text("unit_warnings"):
        parts.append(text("unit_warnings"))
    return "; ".join(parts) or "–"


def _overlap(f):
    """What newer pulls did to this file's rows."""
    parts = []
    if f.get("rows_replaced"):
        parts.append(f"{int(f['rows_replaced']):,} row(s) replaced ({int(f['days_restated']):,} day(s) restated)")
    if f.get("rows_overlap"):
        parts.append(f"{int(f['rows_overlap']):,} identical row(s) set aside")
    return "; ".join(parts) or "–"


def _decision_pill(key):
    label, tone, mark = DECISION[key]
    col = style.colors()[tone]
    return (f'<span class="cp-pill" style="color:{col};background:{col}1f">'
            f'<b style="font-weight:700">{mark}</b>{html.escape(label)}</span>')


def _number(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    return f"{v:,.0f}" if v.is_integer() else f"{v:,.2f}"


def _sentence(text):
    text = str(text)
    return text[:1].upper() + text[1:]


def _issue_rows(history, campaigns):
    """One list item per issue: what was found, what was suggested, and the decision."""
    items = []
    # Identical duplicate rows of one campaign, decided the same way, read better as one line ("05–07 Mar 2025").
    h = history.copy()
    h["group"] = (h[["check", "campaign", "decision", "decided_by"]].astype(str).agg("|".join, axis=1)
                  .where(h["action"] == "drop_duplicate", h["id"]))
    for _, g in h.groupby("group", sort=False):
        r = g.iloc[0]
        key = "auto" if r["decided_by"] == "automatic" and r["decision"] == "approved" else r["decision"]
        dates = pd.to_datetime(g["date"][g["date"].astype(bool)])
        when = ("" if dates.empty else f"{dates.min():%d %b %Y}" if len(dates) == 1 else
                f"{dates.min():%d %b} – {dates.max():%d %b %Y} ({len(dates)} days)")
        where = " · ".join(x for x in [style.campaign_name(r["campaign"]) if r["campaign"] else "",
                                       style.platform_name(r["platform"]), when] if x)
        change = ""
        if r["action"] == "set_value" and pd.notna(r["after"]):
            change = f" Suggested change: {r['column']} {_number(r['before'])} → {_number(r['after'])}."
        elif r["action"] == "set_test_type":
            change = f" Suggested type: {str(r['after']).replace('_', ' ')}."
        reason = style.clean_names(str(r["reason"]).replace("answer n to keep it", "keep it")
                                  .replace("If that's wrong, answer n: the test", "If that's wrong, the test")
                                  .replace("(informs the AVERAGE ROI)", "(it tells us the return per $1)")
                                  .replace("(informs the NEXT-DOLLAR ROI)", "(it tells us what the next $1 brings back)"),
                             campaigns)
        items.append(f'<li><span><b>{html.escape(r["check"])}: {html.escape(where)}</b>'
                     f'<small>{html.escape(_sentence(style.clean_names(r["problem"], campaigns)))}. '
                     f'{html.escape(reason)}{html.escape(change)}</small></span>{_decision_pill(key)}<span></span></li>')
    return f'<ul class="cp-list cp-advice">{"".join(items)}</ul>'


def page():
    client = style.client_picker()
    style.header("How your data was prepared", "From the platform exports to the clean tables the models use.", client)
    paths = client_paths(client)
    tables, report, history = _load(client, _stamp(client))
    campaigns = set(tables["ads_daily"]["campaign"].dropna())

    counts = history["decision"].value_counts() if len(history) else pd.Series(dtype=int)
    auto = int(((history["decided_by"] == "automatic") & (history["decision"] == "approved")).sum()) if len(history) else 0
    cols = st.columns(4)
    cols[0].metric("Files recognised", f"{(report['status'] == 'loaded').sum()} of {len(report)}",
                   help="Each file is recognised by its name first, then by its columns.")
    cols[1].metric("Issues found", len(history), help="In the raw files, before any fix.")
    cols[2].metric("Fixed", int(counts.get("approved", 0)),
                   help=f"{auto} fixed automatically (clear errors only, such as identical duplicate rows); "
                        "the rest approved by a person. Nothing else is changed without approval.")
    cols[3].metric("Kept as is / waiting", f"{int(counts.get('rejected', 0))} / {int(counts.get('waiting', 0))}",
                   help="Kept as is: a person decided the data was right (e.g. a real Black Friday push). "
                        "Waiting: no decision yet, so the last approved data stays in use.")

    # --- 1. Files ---------------------------------------------------------------------------
    mappings = load_mappings()
    with style.card("files", "1. Files received and recognised",
                    help="Each platform exports its own column names and date format. TrueMix recognises the file "
                         "and renames its columns to one standard, using a mapping file per platform."):
        rows = []
        for _, f in report.iterrows():
            problems = [f"{label}: {f[col]}" for col, label in [("missing_columns", "missing columns"),
                                                               ("blank_numbers", "blank numbers")] if f.get(col)]
            problems += [f"{int(f[col])} {label}" for col, label in [("bad_dates", "unreadable dates"),
                                                                     ("bad_numbers", "unreadable numbers")] if f.get(col)]
            rows.append({"File": f["file"], "Recognised as": style.platform_name(f["platform"]) if f["status"] == "loaded" else "Not recognised",
                         "How": f["detected_by"], "Rows": f"{int(f['rows']):,}" if pd.notna(f.get("rows")) else "–",
                         "Dates": (f"{pd.Timestamp(f['first_date']):%d %b %Y} – {pd.Timestamp(f['last_date']):%d %b %Y}"
                                   if pd.notna(f.get("first_date")) else "–"),
                         "Pulled": _pulled(f), "Newer pulls": _overlap(f), "Money": _money(f),
                         "Reading problems": "; ".join(problems) or "None"})
        st.markdown(style.table(pd.DataFrame(rows), right=("Rows",)), unsafe_allow_html=True)
        st.caption("Loaded " + pulls.describe(pulls.summary(report)) + " When two exports cover the same day, the "
                   "newest pull wins: platforms keep correcting recent days.")
        guessed = pulls.guessed_and_matters(report)
        if len(guessed):
            st.warning(f"{', '.join(guessed['file'])}: no pull date in the file, so TrueMix uses when it first saw it. "
                       "If one of these is an old export, its numbers could wrongly replace newer ones: re-add it on "
                       "the Run page with the date it was downloaded.", icon=":material/schedule:")
        st.caption("Open a file to see its own columns, how each was mapped, and its first rows.")
        for _, f in report.iterrows():
            file = paths["data"] / f["file"]
            mapping = detect_platform(file, pd.read_csv(file, nrows=0).columns.tolist(), mappings)[0]
            with st.expander(f"{f['file']}  ·  {style.platform_name(f['platform'])}"):
                if mapping:
                    st.markdown(f"**{KIND.get(mapping['kind'], mapping['kind'])}.** Dates are read as "
                                f"`{mapping['date_format']}`.")
                    st.markdown(style.table(pd.DataFrame([{"Column in the export": k, "TrueMix column": v}
                                                          for k, v in mapping["columns"].items()])),
                                unsafe_allow_html=True)
                st.dataframe(pd.read_csv(file, nrows=5), hide_index=True, width="stretch")
                st.download_button("Download this file", file.read_bytes(), file_name=f["file"], mime="text/csv",
                                   key=f"dl_{f['file']}", icon=":material/download:")

    # --- 2. Issues and decisions --------------------------------------------------------------
    with style.card("issues", "2. Issues found, and what was decided",
                    help="For each issue, TrueMix suggests a fix and explains why. Only clear errors are fixed "
                         "automatically (with a log and an undo); everything that needs judgement waits for a person. "
                         "Every decision is saved, so it is never asked again, and logged in the change log."):
        if history.empty:
            st.success("No issues found in the raw files.", icon=":material/check_circle:")
        else:
            st.markdown(_issue_rows(history, campaigns), unsafe_allow_html=True)
            kept = history[history["decision"] == "rejected"]
            if len(kept):
                st.caption("Kept as is: the checks flag anything unusual, but a real event (like a Black Friday budget "
                           "push) should stay in the data. That call is a person's, not the tool's.")
        if style.read_only():
            st.caption("This is the online demo, so decisions can't be changed here. On your own PC they are made in "
                       "the refresh (python -m src.refresh).")
        else:
            st.caption(f"To decide on new issues, run the refresh: python -m src.refresh {client}")

    # --- 3. What the models receive ------------------------------------------------------------
    with style.card("standard", "3. What the models receive",
                    help="Clean tables in one standard layout, whatever the platform. Ad platforms' own conversion "
                         "counts are kept for reference only; the models explain the sales measured on your site."):
        rows = []
        for name, label in STANDARD.items():
            path = paths["standard"] / f"{name}.csv"
            if not path.exists():
                continue
            t = pd.read_csv(path)
            date = "date" if "date" in t else "start_date" if "start_date" in t else None
            last = "end_date" if "end_date" in t else date
            rows.append({"Table": name, "What it holds": label, "Rows": f"{len(t):,}",
                         "Columns": ", ".join(c for c in t.columns),
                         "Dates": (f"{pd.to_datetime(t[date]).min():%d %b %Y} – {pd.to_datetime(t[last]).max():%d %b %Y}"
                                   if date and len(t) else "–")})
        if rows:
            st.markdown(style.table(pd.DataFrame(rows), right=("Rows",)), unsafe_allow_html=True)
        else:
            st.info("No clean tables published yet. Run the refresh.", icon=":material/hourglass_empty:")
        st.caption("Next: the Data health page checks these tables; the models then run on them.")
