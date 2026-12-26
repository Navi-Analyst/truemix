"""
experiments.py: the dashboard's "Experiments" page (2026-12-17): the lift tests on record, how each model
compares with them, and which test would help most next.

Lift tests are the strongest evidence a marketer has: ads switched off (or the budget changed) for part of
the audience or regions, and the difference measured. TrueMix uses them two ways:
  - to TEACH a model (PyMC-Marketing learns from LT-001 in the demo), and
  - as an INDEPENDENT CHECK of the models that didn't learn from them (LT-002 in the demo).
The page keeps those two apart, so a model is never praised for agreeing with a test it was taught.

Reads saved tables only (lift_tests, model_results, model_fit, trust_actions, trust_whatif, and the test plan
built from them by planning/test_planner.py). Light.
"""

import pandas as pd
import streamlit as st

from src.app import style
from src.app.channel import COMPARED, _test_words, _usd
from src.app.overview import DAYS_PER_MONTH, _current_models, _range
from src.app.what_to_do import _read, what_if_markdown
from src.core.profiles import break_even, choose_target
from src.core.tables import data_version, load_table
from src.visuals import charts

TEST_KIND = {"holdout": "Holdout: ads off for part of the audience or regions",
             "budget change": "Budget change: spend raised or cut for a while"}
NEXT_KIND = {"lift_test": "Holdout test (4 weeks, ads off for about 10% of the audience or regions)",
             "budget_test": "Budget test (raise or cut by about 30% for 6 weeks)"}


def _outcome(says):
    """Group a model-vs-test verdict: learned / agrees / higher / lower / not compared."""
    s = str(says)
    return ("learned" if s.startswith("used to calibrate") else "not compared" if s.startswith("not judged") else
            "agrees" if s.startswith("consistent") else "higher" if "too high" in s else
            "lower" if "too low" in s else "not compared")


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Experiments", "Your lift tests, how each model compares with them, and which test to run next.", client)
    models = _current_models(client, target)
    money = info["is_money"]
    try:
        all_tests = load_table(client, "lift_tests")
    except FileNotFoundError:
        all_tests = pd.DataFrame(columns=["test_id", "target", "campaign", "test_type"])
    tests = all_tests[all_tests["target"] == target]
    other = len(all_tests) - len(tests)

    fit = _read(client, "model_fit", target)
    fit = fit[fit["model"].isin(models)] if len(fit) else fit
    learned_from = set()
    if len(fit) and "calibrated_on" in fit:
        for c in fit["calibrated_on"].astype("string").fillna(""):
            learned_from |= {t for t in str(c).split(",") if t}
    typed = tests["test_type"].astype("string").fillna("").isin(["holdout", "budget_change"])

    # --- Headline numbers ---------------------------------------------------------------
    cols = st.columns(4)
    cols[0].metric("Tests on record", len(tests),
                   help=f"Lift tests measured on your {info['result_name']}."
                        + (f" {other} more measured on another target aren't shown." if other else ""))
    cols[1].metric("Used to teach a model", len(set(tests["test_id"]) & learned_from),
                   help="A model that learned from a test will agree with it, so that test can't check that model.")
    cols[2].metric("Independent checks", int((typed & ~tests["test_id"].isin(learned_from)).sum()),
                   help="Tests no model learned from: the honest check of every model.")
    cols[3].metric("Waiting for a test type", int((~typed).sum()),
                   help="Tests whose type (holdout or budget change) hasn't been confirmed yet. They are kept but not "
                        "used until your analytics team confirms the type in the data review.")

    if tests.empty:
        with style.card("none", "No lift tests yet"):
            st.markdown("Without a test, the models rely on your data and their starting assumptions alone. "
                        "The suggestions below show where one test would settle the most.")
    else:
        # --- The tests on record ------------------------------------------------------------
        with style.card("tests", "Tests you've run",
                        help="The measured result is the extra " + info["result_name"] + " per $1 the test found, with "
                             "its 90% range (ranges are 90% everywhere in TrueMix, so they compare like with like)."):
            rows = []
            for _, t in tests.sort_values("start_date").iterrows():
                kind = str(t.get("test_type") or "")
                budget = kind == "budget_change"
                base = abs(t["spend_change"]) if budget else t["spend_in_test"]
                roi = t["incremental_result"] / base if base else float("nan")
                margin = 1.645 * t["standard_error"] / base if base else float("nan")
                fmt = _usd if money else (lambda v: f"{v:.3f}")
                rows.append({"Test": t["test_id"], "Channel": style.campaign_name(t["campaign"]),
                             "When": f"{pd.Timestamp(t['start_date']):%d %b} – {pd.Timestamp(t['end_date']):%d %b %Y}",
                             "Type": {"holdout": "Holdout", "budget_change": "Budget change"}.get(kind, "Not confirmed yet"),
                             "Measured per $1": f"{fmt(roi)} ({fmt(roi - margin)}–{fmt(roi + margin)})",
                             "Role": "Taught a model" if t["test_id"] in learned_from else
                                     "Independent check" if kind in ("holdout", "budget_change") else "Not used yet"})
            links = {style.campaign_name(c): c for c in tests["campaign"]}
            st.markdown(style.table(pd.DataFrame(rows), right=("Measured per $1",),
                                    pills={"Channel": lambda v: style.linked(v, style.channel_link(client, links[v]))}),
                        unsafe_allow_html=True)

        # --- Models vs tests -------------------------------------------------------------------
        if models:
            from src.measurement.compare import experiment_check            # pandas only
            results = _read(client, "model_results", target)
            results = results[results["model"].isin(models)]
            check = experiment_check(client, results, target, fit=fit)
            check = check[check["type"] != "unknown"] if check is not None else pd.DataFrame()
            if len(check):
                be = break_even(client, target)["value"] or 1.0
                with style.card("compare", "How each model compares with the tests",
                                help="Diamonds are the tests with their 90% range; dots are each model's figure for the "
                                     "same thing (for a holdout: what the model credits the channel with in the test's "
                                     "own weeks). A hollow dot means the model learned from that test, so agreeing "
                                     "with it proves nothing."):
                    st.plotly_chart(style.style_figure(charts.experiments_chart(check, models, style.MODEL_NAMES, be, money)),
                                    width="stretch", theme=None)
                    score = []
                    for m in models:
                        if f"{m}_says" not in check:
                            continue
                        got = check[f"{m}_says"].map(_outcome).value_counts()
                        independent = int(got.drop(["learned", "not compared"], errors="ignore").sum())
                        score.append({"Model": style.model_name(m),
                                      "Agrees with": f"{int(got.get('agrees', 0))} of {independent}" if independent else "–",
                                      "Higher than the test": int(got.get("higher", 0)),
                                      "Lower than the test": int(got.get("lower", 0)),
                                      "Learned from": int(got.get("learned", 0))})
                    st.markdown(style.table(pd.DataFrame(score),
                                            right=("Agrees with", "Higher than the test", "Lower than the test", "Learned from")),
                                unsafe_allow_html=True)
                    st.caption("Counts only tests the model didn't learn from. A scorecard that grows with every test you "
                               "run: with one or two tests, it's a hint, not a verdict.")
                    with st.expander("Each test, model by model"):
                        for _, c in check.iterrows():
                            st.markdown(f"**{c['test']} · {style.campaign_name(c['campaign'])}**: compared with "
                                        f"{COMPARED.get(c['compared_with'], c['compared_with'])}.")
                            st.markdown(style.table(pd.DataFrame(
                                [{"Model": style.model_name(m),
                                  "Model's figure": (_usd if money else (lambda v: f"{v:.3f}"))(c[f"{m}_roi"]),
                                  "Compared with the test": _test_words(c[f"{m}_says"])}
                                 for m in models if f"{m}_says" in c and pd.notna(c[f"{m}_says"])]),
                                right=("Model's figure",)), unsafe_allow_html=True)

    # --- Which test next ---------------------------------------------------------------------
    actions = _read(client, "trust_actions", target)
    actions = actions[actions["kind"].isin(list(NEXT_KIND))] if len(actions) else actions
    whatif = _read(client, "trust_whatif", target)
    if len(whatif) and "data_version" in whatif:
        whatif = whatif[whatif["data_version"].astype(str) == data_version(client)]
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)] if len(results) else results
    names = set(results["campaign"]) if len(results) else set()
    with style.card("next", "Which test would help most next",
                    help="Ranked by how much the answer could change and how much money is at stake: big channels "
                         "the models are least sure about come first. A holdout pins down the return per $1; only a "
                         "budget test shows what the NEXT dollar brings back."):
        if actions.empty:
            st.success("No test is urgent: the models are reasonably sure about your big channels.",
                       icon=":material/check_circle:")
        for i, (_, a) in enumerate(actions.iterrows(), 1):
            st.markdown(f"**{i}. {NEXT_KIND[a['kind']]} on "
                        f"{style.linked(style.campaign_name(a['channel']), style.channel_link(client, a['channel']))}**",
                        unsafe_allow_html=True)
            st.caption(style.clean_names(a["why"], names))
            line = what_if_markdown(whatif, a, names)
            if line:
                st.markdown(line, unsafe_allow_html=True)

    # --- A test plan for every channel (planning/test_planner.py; computed live from the saved tables) -----
    from src.planning.test_planner import TESTS, data_too_old, plan
    tp = plan(client, target, save=False)
    from src.app.about import is_sample
    old = None if is_sample(client) else data_too_old(client)   # no dates from old data (review 2026-12-25 #5);
    #                                                         the sample shop is a fixed snapshot, so it keeps its dates
    with style.card("plan", "Test plan for every channel",
                    help="One test per channel, most useful first. A holdout shows what the channel earns overall; "
                         "a budget test (or the advised move, held steady) shows what the next $1 brings back. "
                         "Holdouts use separate random slices of the audience, so they can run side by side; budget "
                         "changes run one after another, so each can be read on its own. Holiday periods in your "
                         "business calendar are skipped. Sizes are conventions (10% holdout, 30% budget change), "
                         "not yet checked for how small an effect each test could detect."):
        if tp.empty:
            st.info("The test plan appears once the models have run on today's data.")
        else:
            if old is not None:
                st.markdown(f'<p class="cp-card-sub">Your data end {old.day} {old:%b %Y}: refresh them before scheduling '
                            "these tests, so they start from today's spend.</p>", unsafe_allow_html=True)
            name_of = lambda c: style.campaign_name(c)
            links = {name_of(c): c for c in tp["campaign"]}
            unit = _usd if money else (lambda v: f"{v:.3f}")
            amount = (lambda v: ("+" if v > 0 else "-") + style.money(abs(v))) if money else (lambda v: f"{v:+,.0f}")

            def settles(r):
                if r["test"] == "none":
                    return "–"
                what = "Return per $1" if r["measure"] == "average" else "Next $1"
                text = f"{what}: {unit(max(r['now_low'], 0))}–{unit(r['now_high'])} today"
                if pd.notna(r.get("after_low")):
                    text += f", about {unit(r['after_low'])}–{unit(r['after_high'])} after"
                return text

            table = pd.DataFrame({
                "#": tp["rank"].astype(str),
                "Channel": [name_of(c) for c in tp["campaign"]],
                "Test": [TESTS[k] for k in tp["test"]],
                "When": [("–" if pd.isna(a) else "after a data refresh" if old is not None else f"{a:%d %b} – {b:%d %b %Y}")
                         for a, b in zip(tp["start_date"], tp["end_date"])],
                "Ad spend": ["–" if k == "none" else amount(v) for k, v in zip(tp["test"], tp["spend_change"])],
                ("Sales" if money else info["result_name"].capitalize() + "s"):
                    ["–" if k == "none" else f"{amount(lo)} to {amount(hi)}"
                     for k, lo, hi in zip(tp["test"], tp["sales_change_low"], tp["sales_change_high"])],
                "What it settles": [settles(r) for _, r in tp.iterrows()],
            })
            st.markdown(style.table(table, right=("Ad spend", table.columns[5]),
                                    pills={"Channel": lambda v: style.linked(v, style.channel_link(client, links[v]))}),
                        unsafe_allow_html=True)
            st.caption("Sales: the change the models expect during the test, as a range across them. "
                       "How to run each test:")
            for _, r in tp[tp["test"] != "none"].iterrows():
                st.markdown(f"- **{name_of(r['campaign'])}:** {r['design']}" + (f" {r['also']}" if r["also"] else ""))

    # --- How to add a test ---------------------------------------------------------------------
    with st.expander("How to add a test", icon=":material/add_circle:"):
        st.markdown(
            "Put a file named like `lift_tests_export.csv` in the client's data folder, one row per test, then run "
            "the refresh. Columns: **Test ID, Platform, Campaign, Start date, End date, Target** (revenue or "
            "transactions), **Test type** (holdout or budget change; leave blank and TrueMix will suggest one for "
            "you to confirm), **Spend in test, Spend change** (budget changes only), **Incremental result, "
            "Standard error, Method**.\n\n"
            "- **Holdout** (ads off for part of the audience or regions): measures the return per $1.\n"
            "- **Budget change** (spend raised or cut for a while): measures what the next dollar brings back.\n"
            "- Keep at least one test out of the models whenever you can, so there is always an independent check.\n"
            "- Include the disappointing tests too: leaving them out would make the models look better than they are.")
