"""
what_to_do.py: the dashboard's "What to do" page, written for a channel manager (CLAUDE.md "Who uses TrueMix").

Answers "what should I do with each channel?" in plain words:
  - one answer per channel (Room to grow / Keep as is / Consider trimming / Don't move money yet), with one reason
  - at most 3 actions that would make the answers surer (with the "what if" estimate when it was run)
  - "Show the analysis": the models, ranges and checks, for the analytics team

It only reads saved tables (channel_advice, trust_actions, trust_whatif, model_* ...), written by
`python -m src.measurement.trust` after the models have run. Light (pandas and plotly only).
"""

import html

import pandas as pd
import streamlit as st

from src.app import style
from src.core.paths import client_paths, list_clients
from src.core.profiles import break_even, choose_target
from src.core.tables import load_table
from src.visuals import charts


SIGNAL = {"red": "🔴 Blocks a budget move", "amber": "🟠 Worth knowing", "green": "🟢 OK"}


def _read(client, name, target):
    """A saved table for this target, or an empty one if it doesn't exist yet."""
    path = client_paths(client)["results"] / f"{name}.csv"
    if not path.exists():
        return pd.DataFrame()
    table = load_table(client, name)
    return table[table["target"] == target] if "target" in table else table


def _what_if_line(whatif, action):
    """(plain "what if" sentence, caveat or "") for an action, if it was estimated."""
    from src.measurement.trust import weeks_sentence, what_if_caveat, what_if_sentence   # formatting only (pandas)
    if whatif.empty:
        return "", ""
    if action["kind"] == "lift_test":
        w = whatif[(whatif["action"] == "lift_test") & (whatif["channel"] == action["channel"])]
        return (what_if_sentence(w), what_if_caveat(w)) if len(w) else ("", "")
    if action["kind"] == "unexplained_weeks":
        w = whatif[whatif["action"] == "unexplained_weeks"]
        return (weeks_sentence(w, style.MODEL_NAMES), "") if len(w) else ("", "")
    return "", ""


def what_if_markdown(whatif, action, names):
    """The "What if" line as small text, with any caveat behind an (i); "" when there is none."""
    line, caveat = _what_if_line(whatif, action)
    if not line:
        return ""
    return (f'<p class="cp-card-sub">What if: {html.escape(style.clean_names(line, names))}'
            f'{style.info_icon(caveat) if caveat else ""}</p>')


def _names(campaigns):
    names = [style.campaign_name(c) for c in campaigns]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def headline(advice, actions):
    """One plain sentence on top of the page (marketing review #6): what the answers add up to, and the one
    test that would settle the most. Built only from the saved advice and actions."""
    by = {v: advice.loc[advice["verdict"] == v, "campaign"].tolist() for v in ("grow", "trim", "wait", "keep")}
    parts = []
    if by["grow"]:
        parts.append(f"{'One clear opportunity' if len(by['grow']) == 1 else f'{len(by['grow'])} clear opportunities'}: "
                     f"{_names(by['grow'])} could take more")
    if by["trim"]:
        parts.append(f"{_names(by['trim'])} {'brings' if len(by['trim']) == 1 else 'bring'} back less than your "
                     "break-even on the next $1, so trimming could save money")
    if by["wait"]:
        parts.append(f"hold {_names(by['wait'])} until a test settles {'it' if len(by['wait']) == 1 else 'them'}")
    if not parts:
        text = "Your mix is broadly sound: no channel clearly needs more or less money right now."
    else:
        text = "; ".join(parts) + "."
        text = text[0].upper() + text[1:]
        if by["keep"]:
            text += f" The other {len(by['keep'])} can stay as they are."
    tests = actions[actions["kind"].isin(["lift_test", "budget_test"])] if len(actions) else actions
    if len(tests):
        c = tests.iloc[0]["channel"]
        share = advice.set_index("campaign")["spend_share"].get(c)
        text += (f" The test that would settle the most: {style.campaign_name(c)}"
                 + (f" ({share:.0%} of ad spend)." if pd.notna(share) else "."))
    return text


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    advice = _read(client, "channel_advice", target)
    be = break_even(client, target)
    style.header("What to do", "One answer per channel, and what would make it surer.", client)
    if advice.empty:
        st.info("No results yet. Put your latest exports in the data folder and run the refresh "
                f"(python -m src.refresh {client}), or ask your analytics team.", icon=":material/hourglass_empty:")
        return
    log = _read(client, "refresh_log", target)
    if len(log):
        last = log.iloc[-1]
        when = pd.Timestamp(last["refreshed_at"]).strftime("%d %b %Y, %H:%M")
        text = f"Last refreshed {when}."
        if last["auto_fixed"]:
            text += f" {int(last['auto_fixed'])} clear data error(s) were fixed automatically."
        if last["waiting_issues"]:
            st.warning(f"{text} {int(last['waiting_issues'])} data issue(s) are waiting for your analytics team, so these "
                       "answers use the last approved data.", icon=":material/schedule:")
        elif last["auto_fixed"]:
            st.caption(text)

    st.markdown(f'<p class="cp-headline">{html.escape(headline(advice, _read(client, "trust_actions", target)))}</p>',
                unsafe_allow_html=True)

    # --- Headline tiles ---------------------------------------------------
    counts = advice["verdict"].value_counts()
    cols = st.columns(4)
    cols[0].metric("Room to grow", int(counts.get("grow", 0)))
    cols[1].metric("Keep as is", int(counts.get("keep", 0)))
    cols[2].metric("Consider trimming", int(counts.get("trim", 0)))
    cols[3].metric("Don't move money yet", int(counts.get("wait", 0)))

    names = set(advice["campaign"])

    # --- One answer per channel ---------------------------------------------
    with style.card("advice", "Your channels", "Most urgent first. Click a channel for its details; the number on the right is its share of ad spend.",
                    help=f"Based on your {info['result_name']}." + (f" Break-even: {be['text']}." if be["value"] else "")
                         + " Changes are capped at 10%, because that is the change the models measured."):
        st.markdown(style.advice_list([{"title": f"{style.campaign_name(r['campaign'])} · {style.platform_name(r['platform'])}",
                                        "href": style.channel_link(client, r["campaign"]),
                                        "detail": style.clean_names(r["why"], names), "verdict": r["verdict"],
                                        "share": f"{r['spend_share']:.0%}" if pd.notna(r["spend_share"]) else ""}
                                       for _, r in advice.iterrows()]), unsafe_allow_html=True)

    # --- What would help most ------------------------------------------------
    actions = _read(client, "trust_actions", target)
    whatif = _read(client, "trust_whatif", target)
    if len(whatif):                                     # only estimates made on the current data
        from src.core.tables import data_version
        whatif = whatif[whatif.get("data_version", pd.Series("", index=whatif.index)).astype(str) == data_version(client)]
    with style.card("actions", "What would make these answers surer",
                    help="At most three things, most useful first. None of them is required."):
        if actions.empty:
            st.success("Nothing urgent.", icon=":material/check_circle:")
        for _, a in actions.iterrows():
            st.markdown(f"**{int(a['rank'])}. {style.clean_names(a['action'], names)}**")
            st.caption(style.clean_names(a["why"], names))
            line = what_if_markdown(whatif, a, names)
            if line:
                st.markdown(line, unsafe_allow_html=True)

    # --- Show the analysis (for the analytics team) -----------------------------
    with st.expander("Show the analysis (for your analytics team)", icon=":material/analytics:"):
        comparison = _read(client, "model_comparison", target)
        from src.measurement.trust import check_runs           # the same models as the advice (no check-only runs)
        models = sorted({c[:-5] for c in comparison.columns if c.endswith("_mroi")} - set(check_runs(client, target)))
        results = _read(client, "model_results", target)
        results = results[results["model"].isin(models)]
        tabs = st.tabs(["Next-dollar return", "Where extra money stops working", "Fit", "Revenue split", "All checks"])
        with tabs[0]:
            st.plotly_chart(style.style_figure(charts.roi_chart(results, "mroi", break_even=be["value"] or 1.0, names=style.MODEL_NAMES)), width="stretch", theme=None)
            st.caption("Each model's estimate of what the next $1 brings back, with its 90% range.")
        with tabs[1]:
            curves = _read(client, "response_curves", target)
            curves = curves[curves["model"].isin(models)]
            if len(curves):
                st.plotly_chart(style.style_figure(charts.curves_chart(curves, results, result_name=info["result_name"])),
                                width="stretch", theme=None)
                st.caption(f"Daily {info['result_name']} each model expects at each level of daily spend. Where a curve flattens, "
                           "extra money brings back less. The dotted line is today's spend.")
        with tabs[2]:
            preds = _read(client, "model_predictions", target)
            preds = preds[preds["model"].isin(models)]
            if len(preds):
                st.plotly_chart(style.style_figure(charts.fit_chart(preds, info["result_name"], names=style.MODEL_NAMES)),
                                width="stretch", theme=None)
        with tabs[3]:
            split = _read(client, "model_decomposition", target)
            split = split[split["model"].isin(models)]
            if len(split):
                st.plotly_chart(style.style_figure(charts.split_chart(split)), width="stretch", theme=None)
        with tabs[4]:
            checks = _read(client, "trust_check", target)
            if len(checks):
                flagged = checks[checks["status"] != "green"].copy()
                flagged["status"] = flagged["status"].map(SIGNAL)
                flagged["campaign"] = flagged["campaign"].replace("", "whole business")
                st.dataframe(flagged[["status", "campaign", "reason", "suggestion"]].rename(columns={
                    "status": "Signal", "campaign": "Applies to", "reason": "What we found", "suggestion": "What would help"}),
                    hide_index=True, width="stretch")
                st.caption("Only the checks that found something are listed. 🔴 blocks a budget move; 🟠 is worth knowing.")
        names = [style.model_name(m) for m in models]
        st.caption(f"Based on {len(names)} models: {', '.join(names)}. Each has strengths and blind spots, so the advice only "
                   "says 'grow' or 'trim' where all of them agree, instead of trusting any single model. "
                   "To refresh: python -m src.measurement.trust")
