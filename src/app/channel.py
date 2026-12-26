"""
channel.py: the dashboard's "Channel detail" page (2026-12-17): everything TrueMix knows about ONE channel.

For a channel manager who wants to know why a channel got its answer:
  - the advice (Room to grow / Keep as is / ...) with its reason, and the user's own planner limit
  - headline numbers: spend per month, share of ad spend, return per $1 and next $1 (ranges across the models)
  - spend week by week (lift tests shaded), and what each model says the channel brought in
  - where extra money stops working: each model's response curve with "you are here" and the +/-10% zone
  - each model's answer, the lift tests on this channel compared with each model, the platform's own claim
  - the checks that found something and what would make the answer surer

Open it from the menu, or by clicking a channel's name on the Overview or What to do page
(the link carries ?client=...&channel=...). Reads saved tables only. Light (pandas and plotly).
"""

import pandas as pd
import streamlit as st

from src.app import style
from src.app.overview import DAYS_PER_MONTH, _current_models, _range
from src.app.what_to_do import _read, what_if_markdown
from src.core.profiles import break_even, choose_target, client_settings, load_profile, shape_group
from src.core.tables import data_version, load_table
from src.visuals import charts

RECENT_DAYS = 90          # "today's spend": the same last-90-days level the next-dollar return is measured at
STEP = 0.10               # the change the advice and the careful planner consider
# Stats review 2026-12-20 #9: Meridian's curve (slope fixed at 1) always flattens, so for video, awareness and
# prospecting channels its next-dollar figure is a floor set by that assumption, not a finding.
MERIDIAN_NEXT_DOLLAR = ("Google Meridian assumes every extra dollar earns a bit less than the last. So it can never say "
                        "a channel is still on the 'warming-up' part of its curve, and its next-dollar figure here is "
                        "a cautious floor.")


def _learned_here(test_ids, tests):
    """Did the model learn from a lift test on this channel? (test_ids: the model's calibrated_on text)."""
    ids = {t for t in str(test_ids).split(",") if t}
    return bool(ids) and not tests.empty and tests["test_id"].isin(ids).any()


COMPARED = {"what the model says the test would lose": "what each model says this test would lose: the sales missed while "
                                                       "the ads were off in the test's weeks, per $1 not spent",
            "model's ROI in the same weeks": "what each model credits this channel with in the test's own weeks",
            "average ROI (whole period)": "each model's return per $1 over all the data",
            "next-dollar ROI": "each model's next-dollar return"}


def _usd(v):
    """$1.23, and −$0.40 for a negative amount (never "$-0.00")."""
    v = round(float(v), 2) + 0
    return f"−${-v:.2f}" if v < 0 else f"${v:.2f}"


def _test_words(verdict):
    """compare.experiment_check's verdict in plain words."""
    v = str(verdict)
    if v.startswith("used to calibrate"):
        return "Learned from this test"
    if v.startswith("not judged"):
        return "Not compared (test type unknown)"
    words = ("Agrees with the test" if v.startswith("consistent") else
             "Higher than the test" if "too high" in v else
             "Lower than the test" if "too low" in v else v)
    if v.startswith("ranges overlap"):
        words += " (the ranges overlap)"
    if "(weak)" in v:
        words += ", wide range"
    return words


def _own_limit(client, campaign):
    """The user's own budget-planner limit for this campaign, in words (or None)."""
    try:
        own = (client_settings(client).get("guardrails", {}) or {}).get("campaigns", {}).get(campaign) or {}
    except Exception:
        return None
    if own.get("lock"):
        return "Your budget-planner setting: keep this campaign fixed."
    parts = []
    if "max_increase" in own:
        parts.append(f"add at most {own['max_increase']:.0%}")
    if "max_decrease" in own:
        parts.append(f"cut at most {own['max_decrease']:.0%}")
    return f"Your budget-planner setting: {' and '.join(parts)}." if parts else None


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Channel detail", "Everything TrueMix knows about one channel, and why it got its answer.", client)
    models = _current_models(client, target)
    if not models:
        st.info("No up-to-date model results yet. Put your latest exports in the data folder and run the refresh "
                f"(python -m src.refresh {client}), or ask your analytics team.", icon=":material/hourglass_empty:")
        return

    ads = load_table(client, "ads_daily")
    platform_of = ads.groupby("campaign")["platform"].first().to_dict()
    end = ads["date"].max()
    recent_start = end - pd.Timedelta(days=RECENT_DAYS - 1)
    before = (recent_start - pd.Timedelta(days=RECENT_DAYS), recent_start - pd.Timedelta(days=1))
    recent = ads[ads["date"] >= recent_start].groupby("campaign")["spend"].sum()
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)]
    order = sorted(results["campaign"].unique(), key=lambda c: -recent.get(c, 0.0))

    # Which channel: a link (?channel=...) on the first visit, then the picker.
    wanted = st.query_params.get("channel")
    if "channel_pick" not in st.session_state or st.session_state["channel_pick"] not in order:
        st.session_state["channel_pick"] = wanted if wanted in order else order[0]
    campaign = st.selectbox("Channel", order, key="channel_pick",
                            format_func=lambda c: f"{style.campaign_name(c)} · {style.platform_name(platform_of.get(c, ''))}")
    st.query_params["client"], st.query_params["channel"] = client, campaign       # so the address can be shared
    name, platform = style.campaign_name(campaign), platform_of.get(campaign, "")
    mine = results[results["campaign"] == campaign]
    money = info["is_money"]
    be = break_even(client, target)

    # --- The answer ---------------------------------------------------------------
    advice = _read(client, "channel_advice", target)
    row = advice[advice["campaign"] == campaign]
    names = set(results["campaign"])
    with style.card("answer", f"What to do with {name}"):
        if len(row):
            r = row.iloc[0]
            st.markdown(f"{style.verdict_pill(r['verdict'])} &nbsp; **{r['headline']}**", unsafe_allow_html=True)
            st.markdown(style.clean_names(r["why"], names))
        else:
            st.markdown("No advice yet for this channel. Run the refresh to get one.")
        from src.app.evidence import holdout_tests, test_line
        t = holdout_tests(client, target, models).get(campaign)
        if t:
            st.markdown(f"**Lift test:** {test_line(t, money)}")
            if money and len(mine) and mine["mroi"].max() < t["low"]:
                st.markdown(f"Return per $1 and next $1 are different questions. The test measured everything "
                            f"{name} brings in, mostly from its first dollars. Extra spend reaches people less likely "
                            f"to buy, so each extra $1 brings back less: "
                            f"{_range(mine['mroi'].tolist(), _usd)} across the models.")
        own = _own_limit(client, campaign)
        if own:
            st.caption(own)

    # --- Headline numbers ------------------------------------------------------------
    c_ads = ads[ads["campaign"] == campaign]
    per_month = lambda a, b: c_ads.loc[(c_ads["date"] >= a) & (c_ads["date"] <= b), "spend"].sum() / RECENT_DAYS * DAYS_PER_MONTH
    now, earlier = per_month(recent_start, end), (per_month(*before) if before[0] >= ads["date"].min() else None)
    cols = st.columns(4)
    cols[0].metric("Spend per month", style.money(now),
                   f"{now / earlier - 1:+.0%} vs the 3 months before" if earlier else None, delta_color="off",
                   help="Average month over the last 3 months of data.")
    cols[1].metric("Share of ad spend", f"{recent.get(campaign, 0.0) / recent.sum():.0%}" if recent.sum() else "–",
                   help="Of all ad spend in the last 3 months.")
    if money:
        cols[2].metric("Return per $1", _range(mine["roi"].tolist(), lambda v: f"${v:.2f}"),
                       help=f"All the {info['result_name']} this channel caused, divided by all its spend. "
                            "Range from the lowest to the highest model's middle answer.")
        cols[3].metric("Next $1 brings back", _range(mine["mroi"].tolist(), lambda v: f"${v:.2f}"),
                       help="What 10% more spend at today's level would bring back per extra $1. This is what a budget "
                            "change affects. Range from the lowest to the highest model's middle answer.")
    else:
        cols[2].metric("Ad spend per extra order", _range([1 / v for v in mine["roi"] if v > 0], lambda v: f"${v:,.0f}"),
                       help="All this channel's spend divided by the extra orders it caused. Range across the models.")
        cols[3].metric("Cost of the next extra order", _range([1 / v for v in mine["mroi"] if v > 0], lambda v: f"${v:,.0f}"),
                       help="What one more order costs if you add 10% at today's level. Range across the models.")

    # --- Over time --------------------------------------------------------------------
    tests = pd.DataFrame()
    try:
        tests = load_table(client, "lift_tests")
        tests = tests[(tests["target"] == target) & (tests["campaign"] == campaign)]
    except FileNotFoundError:
        pass
    events = [{"start": t["start_date"], "end": t["end_date"], "kind": "test", "label": f"Lift test {t['test_id']}"}
              for _, t in tests.iterrows()]
    color = style.platform_colors().get(platform, charts.INK_2)
    with style.card("time", "Week by week",
                    help="Complete Monday–Sunday weeks. Shaded weeks are lift tests on this channel. "
                         "Each model splits your sales its own way, so their lines differ."):
        tab_spend, tab_credit = st.tabs(["Spend", f"{info['result_name'].capitalize()} it brought in"])
        with tab_spend:
            st.plotly_chart(style.style_figure(charts.channel_spend_chart(c_ads, color, events)),
                            width="stretch", theme=None)
        with tab_credit:
            split = _read(client, "model_decomposition", target)
            split = split[split["model"].isin(models)]
            st.plotly_chart(style.style_figure(charts.channel_credit_chart(split, campaign, style.MODEL_NAMES, money)),
                            width="stretch", theme=None)

    # --- Where extra money stops working -------------------------------------------------
    curves = _read(client, "response_curves", target)
    curves = curves[curves["model"].isin(models) & (curves["campaign"] == campaign)]
    today = recent.get(campaign, 0.0) / RECENT_DAYS
    with style.card("curve", "Where extra money stops working",
                    help=f"Daily {info['result_name']} each model expects this channel to cause at each level of daily "
                         "spend, with its 90% range. Where a curve flattens, extra money brings back less. The dotted "
                         f"line is today's spend (last 3 months); the shaded zone is ±{STEP:.0%}, the change the advice "
                         "and the budget planner consider."):
        if len(curves):
            st.plotly_chart(style.style_figure(charts.channel_curve_chart(curves, today, style.MODEL_NAMES,
                                                                          info["result_name"], money, STEP)),
                            width="stretch", theme=None)
        if today <= 0:
            st.caption("This channel spent nothing in the last 3 months, so there is no 'today' to mark.")

    # --- Each model's answer and the lift tests -------------------------------------------
    fit = _read(client, "model_fit", target)
    learned = dict(zip(fit["model"], fit.get("calibrated_on", pd.Series("", index=fit.index)).astype("string").fillna("")))
    with style.card("models", "What each model says",
                    help="No model is picked as \"best\": a good fit doesn't prove its returns are right. "
                         "\"How much the data taught it\" compares the model's range with the default starting "
                         "assumption, the same for every model (PyMC-Marketing and Google Meridian); a lift test "
                         "counts as something the model learned."):
        rows = []
        fmt = (lambda e, lo, hi: f"{_usd(e)} ({_usd(lo)}–{_usd(hi)})") if money else \
              (lambda e, lo, hi: f"{e + 0:.3f} ({lo + 0:.3f}–{hi + 0:.3f})")
        for m in models:
            r = mine[mine["model"] == m]
            if r.empty:
                continue
            r = r.iloc[0]
            ratio = r.get("posterior_to_prior_width")
            taught = ("–" if pd.isna(ratio) else "Mostly assumption" if ratio > 0.7 else
                      "Some" if ratio > 0.4 else "A lot")
            if taught in ("A lot", "Some") and _learned_here(learned.get(m, ""), tests):
                taught += " (from the lift test)"
            rows.append({"Model": style.model_name(m),
                         "Return per $1" if money else "Orders per $1": fmt(r["roi"], r["roi_low"], r["roi_high"]),
                         "Next $1 brings back" if money else "Next $1 brings": fmt(r["mroi"], r["mroi_low"], r["mroi_high"]),
                         "Learned from a lift test": str(learned.get(m, "")) or "No",
                         "How much the data taught it": taught})
        table = pd.DataFrame(rows)
        st.markdown(style.table(table, right=tuple(table.columns[1:3])), unsafe_allow_html=True)
        if "meridian_mmm" in set(mine["model"]) and shape_group(campaign, platform, load_profile(client)) == "s_allowed":
            st.caption(MERIDIAN_NEXT_DOLLAR)
        if be["value"] and money:
            st.caption(f"Break-even: {be['text']}. The ranges are 90% ranges.")

        # The platform's own figure, next to the models (platforms count sales the ads didn't cause).
        claimed_value = c_ads["conv_value" if money else "conversions"].sum()
        if c_ads["spend"].sum() > 0 and claimed_value > 0:
            claim = claimed_value / c_ads["spend"].sum()
            text = f"${claim:.2f} back per $1" if money else f"{claim:.3f} orders per $1"
            owner = style.platform_name(platform)
            st.markdown(f"**{owner}{chr(39) if owner.endswith('s') else chr(39) + 's'} own report:** {text}, over the same period. "
                        "Platforms count every sale their ads touched, including people who would have bought anyway; "
                        f"TrueMix measures the extra {info['result_name']} on your site.")

    with style.card("tests", "Lift tests on this channel",
                    help="A lift test switches ads off (or changes the budget) for part of your audience or regions, "
                         "and measures the difference. It is the strongest evidence there is. A model that learned "
                         "from a test isn't an independent check of it."):
        if tests.empty:
            st.markdown(f"No lift test on {name} yet.")
        else:
            from src.measurement.compare import experiment_check          # pandas only
            check = experiment_check(client, results, target, fit=fit)
            check = check[check["campaign"] == campaign] if check is not None else pd.DataFrame()
            for _, t in tests.iterrows():
                c = check[check["test"] == t["test_id"]]
                if c.empty:
                    continue
                c = c.iloc[0]
                lo, hi = (float(x) for x in c["test_range"].split("-"))
                kind = {"holdout": "ads off for part of the audience", "budget change": "a budget change"}.get(c["type"], "type unknown")
                unit = _usd if money else (lambda v: f"{v:.3f}")
                st.markdown(f"**{t['test_id']}** · {pd.Timestamp(t['start_date']):%d %b} – {pd.Timestamp(t['end_date']):%d %b %Y} "
                            f"· {kind}: measured **{unit(c['test_roi'])}** back per $1 (90% range {unit(lo)}–{unit(hi)}).")
                verdicts = [{"Model": style.model_name(m), "Model's figure": unit(c[f"{m}_roi"]),
                             "Compared with the test": _test_words(c[f"{m}_says"])}
                            for m in models if f"{m}_says" in c and pd.notna(c[f"{m}_says"])]
                if verdicts:
                    st.markdown(style.table(pd.DataFrame(verdicts), right=("Model's figure",)), unsafe_allow_html=True)
                st.caption("Compared with " + COMPARED.get(c["compared_with"], c["compared_with"]) + ".")

    # --- Checks and what would help ------------------------------------------------------
    checks = _read(client, "trust_check", target)
    flagged = checks[(checks.get("campaign", pd.Series(dtype=str)) == campaign) & (checks["status"] != "green")] \
        if len(checks) else pd.DataFrame()
    actions = _read(client, "trust_actions", target)
    actions = actions[actions["channel"] == campaign] if len(actions) else actions
    whatif = _read(client, "trust_whatif", target)
    if len(whatif) and "data_version" in whatif:
        whatif = whatif[whatif["data_version"].astype(str) == data_version(client)]
    with style.card("checks", "What would make this answer surer",
                    help="The checks TrueMix runs on the data and the models. Red blocks a budget move until it's "
                         "resolved; amber is worth knowing. Only checks that found something are listed."):
        if flagged.empty and actions.empty:
            st.success(f"No warnings on {name}.", icon=":material/check_circle:")
        for _, f in flagged.drop_duplicates("reason").iterrows():
            mark = "🔴" if f["status"] == "red" else "🟠"
            st.markdown(f"{mark} {style.clean_names(f['reason'], names)}")
            if isinstance(f.get("suggestion"), str) and f["suggestion"]:
                st.caption(style.clean_names(f["suggestion"], names))
        for _, a in actions.iterrows():
            st.markdown(f"**Suggested next step:** {style.clean_names(a['action'], names)}")
            line = what_if_markdown(whatif, a, names)
            if line:
                st.markdown(line, unsafe_allow_html=True)

    # --- Ask about this channel (2026-12-21) -------------------------------------------
    from src.app.ask import channel_question_ids, reply, _label
    with style.card("ask", f"Ask about {name}",
                    help="Answers come only from the saved results, the same figures as the rest of TrueMix. "
                         "For a question in your own words, open Ask TrueMix."):
        qid = st.selectbox("Question", channel_question_ids(), key="channel_ask_q",
                           format_func=lambda q: _label(q, campaign))
        st.markdown(reply(client, target, qid, campaign))
        st.caption("For a question in your own words, open **Ask TrueMix** in the menu.")
