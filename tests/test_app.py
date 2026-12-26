"""The dashboard runs without errors (Streamlit's own test runner, no browser needed)."""

import re

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.app.placeholders import PLANNED


def _app(role="Analyst"):
    at = AppTest.from_file("../app.py", default_timeout=60)      # path is relative to this tests folder
    if role:
        at.session_state["role"] = role                          # the "View as" switch (None = a first visit)
    return at


def _tiles(at):
    return {m.label: m.value for m in at.metric}


def _data_health():
    return AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                               "from src.app.data_health import page\npage()", default_timeout=60)


def test_data_health_shows_the_data_the_models_use_by_default(demo_copy):
    at = _data_health().run()
    assert not at.exception
    assert at.title[0].value == "Data health"
    tiles = _tiles(at)
    assert tiles["Open issues"] == "0"         # the Black Friday push you chose to keep is reviewed, not open
    assert tiles["Data status"] == "All good"
    assert any("reviewed and kept as is" in m.value for m in at.markdown)   # shown in the checks list, not as a warning
    charts = [c.proto.spec for c in at.get("plotly_chart")]
    assert any("Google Ads" in spec for spec in charts) and not any('"google_ads"' in spec for spec in charts)


def test_data_health_raw_exports(demo_copy):
    at = _data_health().run()
    at.segmented_control[0].set_value("Raw exports").run()
    assert not at.exception
    tiles = _tiles(at)
    assert tiles["Open issues"] == "9"                   # the planted errors + LT-002's blank test type
    assert tiles["Data status"] == "Needs fixes"


@pytest.mark.parametrize("name", list(PLANNED))
def test_placeholder_page_runs(name):
    at = AppTest.from_string(f"from src.app.placeholders import placeholder\nplaceholder({name!r})()").run()
    assert not at.exception
    assert at.title[0].value == name and "Coming soon" in at.info[0].value


def _what_to_do():
    return AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                               "from src.app.what_to_do import page\npage()", default_timeout=60)


def test_a_first_visit_opens_on_the_overview_in_the_executive_view(demo_copy):
    at = _app(role=None).run()
    assert not at.exception
    assert at.title[0].value == "Overview"
    assert at.segmented_control(key="role_pick").value == "Executive"


def test_each_role_opens_on_its_home_page_and_can_switch(demo_copy):
    at = _app(role=None).run()
    at.segmented_control(key="role_pick").set_value("Marketer").run()
    assert not at.exception and at.title[0].value == "What to do"
    at.segmented_control(key="role_pick").set_value("Analyst").run()
    assert not at.exception and at.title[0].value == "Overview"
    assert at.session_state["role"] == "Analyst"


def test_overview_is_the_first_page_and_waits_for_results(demo_copy):
    at = _app().run()
    assert not at.exception
    assert at.title[0].value == "Overview"
    assert "No up-to-date model results yet" in at.info[0].value


def test_overview_shows_headline_numbers_and_every_channel(demo_copy):
    import shutil
    from src.core.paths import PROJECT_ROOT, client_paths
    for f in (PROJECT_ROOT / "clients" / "demo_ecommerce" / "results").glob("*.csv"):
        shutil.copy(f, client_paths(demo_copy)["results"] / f.name)
    at = _app().run()
    assert not at.exception
    tiles = _tiles(at)
    assert {"Ad spend per month", "Revenue per month", "Share driven by ads", "Return per $1 of ads"} <= set(tiles)
    assert " – " in tiles["Share driven by ads"]                       # a range across the models, not one number
    page = " ".join(m.value for m in at.markdown)
    table = page.split('class="cp-table"')[1]
    assert table.count("<tr>") == 8 and "Search NonBrand" in table and "Consider trimming" in table   # demo margin 50%


def test_what_to_do_waits_for_results(demo_copy):
    at = _what_to_do().run()
    assert not at.exception
    assert at.title[0].value == "What to do"
    assert "No results yet" in at.info[0].value


def test_what_to_do_shows_one_answer_per_channel(demo_copy):
    import shutil
    from src.core.paths import PROJECT_ROOT, client_paths
    for f in (PROJECT_ROOT / "clients" / "demo_ecommerce" / "results").glob("*.csv"):   # the demo's saved results
        shutil.copy(f, client_paths(demo_copy)["results"] / f.name)
    at = _what_to_do().run()
    assert not at.exception
    tiles = _tiles(at)
    # Demo profit margin 50% (break-even $2.00): the 4 channels every model puts below it (all 4 right by the answer key)
    assert tiles["Consider trimming"] == "4" and tiles["Keep as is"] == "3" and tiles["Room to grow"] == "0"
    page = " ".join(m.value for m in at.markdown)
    assert "Search NonBrand" in page and "Consider trimming" in page and "$2.00 (your break-even)" in page
    assert "Run a lift test on Prospecting Broad" in page
    assert at.expander[0].label.startswith("Show the analysis")


def test_what_to_do_warns_when_data_issues_wait(demo_copy):
    import shutil
    import pandas as pd
    from src.core.paths import PROJECT_ROOT, client_paths
    results = client_paths(demo_copy)["results"]
    for f in (PROJECT_ROOT / "clients" / "demo_ecommerce" / "results").glob("*.csv"):
        shutil.copy(f, results / f.name)
    pd.DataFrame([{"refreshed_at": "2026-12-15T10:00:00", "target": "revenue", "data_updated": False, "auto_fixed": 2,
                   "waiting_issues": 1, "models_run": "", "models_refused": "", "models_unchanged": "regression",
                   "note": "Negative values: google_ads Search_Brand"}]).to_csv(results / "refresh_log.csv", index=False)
    at = _what_to_do().run()
    assert not at.exception
    assert "waiting for your analytics team" in at.warning[0].value and "2 clear data error" in at.warning[0].value


def _planner(role="Marketer"):
    """The planner opens on "Shift" for marketers and analysts, on "Cut budget" for executives."""
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.budget_planner import page\npage()", default_timeout=60)
    at.session_state["role"] = role
    return at


def test_budget_planner_opens_on_cut_budget_for_executives(demo_copy):
    _demo_results(demo_copy)
    at = _planner("Executive").run()
    assert not at.exception and at.segmented_control[0].value == "Cut budget"
    assert "Budget to take out" in _tiles(at)


def test_budget_planner_waits_for_results(demo_copy):
    at = _planner().run()
    assert not at.exception
    assert at.title[0].value == "Budget planner" and "No up-to-date model results yet" in at.info[0].value


def _demo_results(client):
    import shutil
    from src.core.paths import PROJECT_ROOT, client_paths
    for f in (PROJECT_ROOT / "clients" / "demo_ecommerce" / "results").glob("*.csv"):
        shutil.copy(f, client_paths(client)["results"] / f.name)


def test_budget_planner_shows_careful_shifts_and_the_impact_range(demo_copy):
    _demo_results(demo_copy)
    at = _planner().run()
    assert not at.exception
    assert _tiles(at)["Campaigns to change"] == "7"
    page = " ".join(m.value for m in at.markdown)
    assert "Move money in" in page and "Prospecting Broad" in page and "+10%" in page
    assert "a month (" in page and "of your revenue" in page          # impact on the target, as a range
    assert "direction, not a forecast" in " ".join(c.value for c in at.caption)
    assert at.expander[0].label.startswith("Your limits") and at.expander[-1].label.startswith("Each model's own plan")


def test_budget_planner_respects_a_campaign_the_user_keeps_fixed(demo_copy):
    import json
    from src.core.paths import client_paths
    _demo_results(demo_copy)
    (client_paths(demo_copy)["root"] / "settings.json").write_text(json.dumps(
        {"guardrails": {"campaigns": {"Prospecting_Broad": {"lock": True}, "Search_Brand": {"max_decrease": 0.0}}}}))
    at = _planner().run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    row = lambda c: page.split(c + " ·")[1].split("</li>")[0]
    assert "Stays at" in row("Prospecting Broad") and "Kept fixed." in row("Prospecting Broad")
    assert "Take out" not in row("Search Brand")                       # max decrease 0%


def test_budget_planner_add_budget_starts_from_an_even_spread(demo_copy):
    _demo_results(demo_copy)
    at = _planner().run()
    at.segmented_control[0].set_value("Add budget").run()
    assert not at.exception
    assert "Extra budget to place" in _tiles(at)
    page = " ".join(m.value for m in at.markdown)
    assert "**Your split:**" in page and "**Even spread:**" in page and "back per extra $1" in page


def test_budget_planner_cut_budget_starts_from_an_even_cut(demo_copy):
    _demo_results(demo_copy)
    at = _planner().run()
    at.segmented_control[0].set_value("Cut budget").run()
    assert not at.exception
    assert "Budget to take out" in _tiles(at)
    page = " ".join(m.value for m in at.markdown)
    assert "**Your cut:**" in page and "**Even cut:**" in page and "lost per $1 cut" in page
    assert any("raises profit" in c.value for c in at.caption)          # the demo has trim channels and a margin


def test_what_changed_adds_up_and_shows_every_driver(demo_copy):
    """Source of change (2026-12-23): for every model, the period before + each driver's change = this period,
    both totals measured on the site; the page shows the bridge and every driver with a range."""
    from src.app.overview import _current_models
    from src.app.source_of_change import bridge
    _demo_results(demo_copy)
    models = _current_models(demo_copy, "revenue")
    for back in (None, 52):
        table, facts = bridge(demo_copy, "revenue", models, 26, back)
        for _, g in table.groupby("model"):
            assert facts["actual_before"] + g["change"].sum() == pytest.approx(facts["actual_now"], rel=1e-9)
        assert facts["now"][0] - facts["before"][0] == pd.Timedelta(weeks=26 if back is None else 52)
    assert bridge(demo_copy, "revenue", models, 104)[0] is None                  # not enough weeks: a plain reason
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.source_of_change import page\npage()", default_timeout=60)
    at.session_state["client"] = demo_copy
    at.run()
    assert not at.exception
    assert "Change driven by ads" in _tiles(at)
    page = " ".join(m.value for m in at.markdown)
    assert "Search Brand" in page and "Not explained" in page and "Range across the models" in page


def test_online_demo_never_saves(demo_copy, monkeypatch):
    """With TRUEMIX_READ_ONLY on (the public demo), no page offers a Save button, so visitors can't change
    the shared demo files."""
    monkeypatch.setenv("TRUEMIX_READ_ONLY", "1")
    _demo_results(demo_copy)
    for module in ("budget_planner", "settings"):
        at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                                 f"from src.app.{module} import page\npage()", default_timeout=60).run()
        assert not at.exception, module
        assert not any("Save" in b.label for b in at.button), module


def _accuracy():
    return AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                               "from src.app.accuracy import page\npage()", default_timeout=60)


def test_accuracy_waits_for_results(demo_copy):
    at = _accuracy().run()
    assert not at.exception
    assert at.title[0].value == "Model accuracy" and "No up-to-date model results yet" in at.info[0].value


def test_accuracy_compares_hidden_weeks_with_a_simple_guess(demo_copy):
    _demo_results(demo_copy)
    at = _accuracy().run()
    assert not at.exception
    tiles = _tiles(at)
    assert {"Simple baseline", "Robyn method (Python version)", "PyMC-Marketing", "Simple guess"} <= set(tiles)
    assert all(v.endswith("% off") for v in tiles.values())
    page = " ".join(m.value for m in at.markdown)
    assert "better than a simple guess" in page                     # demo: 1.6-1.9% vs 13.9%
    assert "Search Brand" in page and "never picks" in page          # the widest disagreement, said plainly
    assert "Passed (0 divergences" in page                           # Model 3's sampler checks
    assert at.expander[0].label.startswith("Against the answer key")  # the demo has one


def _channel(channel=None):
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.channel import page\npage()", default_timeout=60)
    if channel:
        at.query_params["channel"] = channel
    return at


def test_channel_detail_waits_for_results(demo_copy):
    at = _channel().run()
    assert not at.exception
    assert at.title[0].value == "Channel detail" and "No up-to-date model results yet" in at.info[0].value


def test_channel_detail_opens_the_linked_channel_and_explains_it(demo_copy):
    """A link (?channel=Search_Brand) opens that channel: its advice, the models' range, the lift test compared
    with each model (the calibrated model is not counted as an independent check) and the platform's own claim."""
    _demo_results(demo_copy)
    at = _channel("Search_Brand").run()
    assert not at.exception
    assert at.selectbox(key="channel_pick").value == "Search_Brand"
    tiles = _tiles(at)
    from src.app.overview import _current_models
    from src.core.paths import client_paths
    res = pd.read_csv(client_paths(demo_copy)["results"] / "model_results.csv")
    roi = res[res["model"].isin(_current_models(demo_copy, "revenue")) & (res["campaign"] == "Search_Brand")
              & (res["target"] == "revenue")]["roi"]                     # the range across the models that count
    assert tiles["Return per $1"] == f"${roi.min():.2f} – ${roi.max():.2f}" and tiles["Share of ad spend"].endswith("%")
    page = " ".join(m.value for m in at.markdown)
    assert "What to do with Search Brand" in page and "Consider trimming" in page
    assert "LT-001" in page and "Learned from this test" in page and "Lower than the test" in page
    assert "Google Ads' own report:" in page and "$-" not in page
    assert at.query_params["channel"] == "Search_Brand"              # the address can be shared


def test_overview_and_what_to_do_link_each_channel_to_its_detail_page(demo_copy):
    _demo_results(demo_copy)
    for module in ("overview", "what_to_do"):
        at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                                 f"from src.app.{module} import page\npage()", default_timeout=60).run()
        assert not at.exception, module
        page = " ".join(m.value for m in at.markdown)
        assert f"channel?client={demo_copy}&amp;channel=Search_NonBrand" in page, module


def _experiments():
    return AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                               "from src.app.experiments import page\npage()", default_timeout=60)


def test_experiments_page_keeps_taught_and_independent_tests_apart(demo_copy):
    """Demo: LT-001 taught PyMC-Marketing, LT-002 is the independent check. A model is never scored on a
    test it learned from, and the next suggested test comes from the trust check."""
    _demo_results(demo_copy)
    at = _experiments().run()
    assert not at.exception
    tiles = _tiles(at)
    assert (tiles["Tests on record"], tiles["Used to teach a model"], tiles["Independent checks"]) == ("2", "1", "1")
    page = " ".join(m.value for m in at.markdown)
    assert "Taught a model" in page and "Independent check" in page
    pymc = page.split("<td class=\"\">PyMC-Marketing</td>")[1].split("</tr>")[0]
    # LT-002 only (LT-001 counted as "learned from"); judged on what going dark loses, PyMC-Marketing agrees with it
    # (stats review 2026-12-20 #2)
    assert "1 of 1" in pymc
    assert "Holdout test" in page and "Prospecting Broad" in page
    # The test plan: every spending channel gets a test, most useful first (planning/test_planner.py)
    assert "Test plan for every channel" in " ".join(str(e.proto) for e in at.get("markdown") + at.get("caption")) \
        or "Test plan for every channel" in page
    assert "Budget test" in page and "Measure the move" in page and "Switch the ads off for 10%" in page


def test_experiments_page_without_tests_still_suggests_one(demo_copy):
    from src.core.paths import client_paths
    _demo_results(demo_copy)
    (client_paths(demo_copy)["standard"] / "lift_tests.csv").unlink()
    at = _experiments().run()
    assert not at.exception
    assert _tiles(at)["Tests on record"] == "0"
    page = " ".join(m.value for m in at.markdown)
    assert "No lift tests yet" in page and "Which test would help most next" in page


def test_data_preparation_shows_files_issues_and_decisions(demo_copy):
    """The demo's 6 files are recognised; the planted issues and the Black Friday spike are listed with the
    decision taken (the spike kept as a person's call); nothing here can be changed."""
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.preparation import page\npage()", default_timeout=60).run()
    assert not at.exception
    tiles = _tiles(at)
    assert tiles["Files recognised"] == "6 of 6" and tiles["Issues found"] == "9" and tiles["Kept as is / waiting"] == "1 / 0"
    page = " ".join(m.value for m in at.markdown)
    assert "Reporting starts" in page and "Amount spent (USD)" in page            # Meta's own column names, mapped
    assert "05 Mar – 07 Mar 2025 (3 days)" in page and "Kept as is: a person" in page
    assert "answer n" not in page
    assert not any("Save" in b.label or "Approve" in b.label for b in at.button)


def test_fix_history_marks_undecided_issues_as_waiting(demo_copy):
    import json
    from src.core.paths import client_paths
    from src.data_ops.fixes import fix_history
    rules = client_paths(demo_copy)["rules"]
    kept = [r for r in json.loads(rules.read_text()) if r["check"] != "Negative values"]
    rules.write_text(json.dumps(kept))
    h = fix_history(demo_copy)
    waiting = h[h["decision"] == "waiting"]
    assert list(waiting["check"]) == ["Negative values"] and waiting["action"].iloc[0] == "set_value"
    assert (h.loc[h["check"] == "Spend spikes", "decision"].tolist() == ["approved", "rejected"])


# --- Marketing review 2026-12-17: consistency between pages ------------------------------------------------

def _page_text(module, channel=None):
    import re
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             f"from src.app.{module} import page\npage()", default_timeout=90)
    if channel:
        at.query_params["channel"] = channel
    if module == "budget_planner":
        at.session_state["role"] = "Marketer"            # the "Shift" mode these checks read
    at.run()
    assert not at.exception, module
    text = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption]
                    + [b.value for b in list(at.info) + list(at.warning) + list(at.success)]
                    + [f"{m.label} {m.value}" for m in at.metric])
    return at, re.sub(r"<[^>]+>", "\n", text)


def test_planner_never_contradicts_what_to_do_without_saying_why(demo_copy):
    """Every move shows What to do's answer; a "Keep as is" channel that moves gets the explanation; a move
    against "Room to grow" / "Consider trimming" is never left unexplained."""
    _demo_results(demo_copy)
    from src.app.budget_planner import KEEP_VS_SHIFT
    _, text = _page_text("budget_planner")
    moves = [line for line in text.split("\n") if " a month: " in line]
    assert moves and all("What to do:" in line for line in moves)
    if any("What to do: Keep as is" in line for line in moves):
        assert "Why can a channel marked" in text and "This plan answers a different question" in text, moves
    assert not any(line.startswith("Take out") and "Room to grow" in line for line in moves)
    for line in moves:
        if line.startswith("Add") and "Consider trimming" in line:
            assert "What to do suggests trimming" in text


def test_lift_test_is_shown_next_to_the_models(demo_copy):
    _demo_results(demo_copy)
    _, text = _page_text("channel", "Search_Brand")
    assert "Your lift test (Mar 2026) measured $3.44 per $1" in text and re.search(r"2 of [34] models are below it", text)
    assert "PyMC-Marketing learned from it" in text and "different questions" in text
    _, text = _page_text("overview")
    assert "$3.44 · 2 models below" in text
    _, text = _page_text("budget_planner")
    assert "Its lift test measured $3.44 per $1 for the whole channel" in text


def test_one_model_set_everywhere(demo_copy):
    """The advice and warnings use the same models as the tiles: every current model except the check-only runs
    without the lift test (Models 1-3, plus Meridian when its results are saved)."""
    import pandas as pd
    from src.core.paths import client_paths
    from src.measurement import trust
    _demo_results(demo_copy)
    out = trust.run(demo_copy, "revenue", say=lambda *a: None)
    results = pd.read_csv(client_paths(demo_copy)["results"] / "model_results.csv")
    checks = set(trust.check_runs(demo_copy, "revenue"))
    assert {"pymc_mmm_uncalibrated"} <= checks
    main = results[(results["target"] == "revenue") & ~results["model"].isin(checks)]
    span = main.groupby("campaign")["mroi"].agg(["min", "max"])
    for _, a in out["advice"].iterrows():
        assert span.loc[a["campaign"], "min"] - 1e-9 <= a["next_dollar"] <= span.loc[a["campaign"], "max"] + 1e-9
    import re
    disagree = out["table"][(out["table"]["check"] == "models_disagree") & (out["table"]["status"] != "green")]
    for _, r in disagree.iterrows():
        lo, hi = (float(x) for x in re.search(r"\$(-?\d+\.\d\d) to \$(-?\d+\.\d\d)", r["reason"]).groups())
        assert abs(lo - span.loc[r["campaign"], "min"]) < 0.006 and abs(hi - span.loc[r["campaign"], "max"]) < 0.006
    assert "pymc_mmm_uncalibrated_mroi" in pd.read_csv(client_paths(demo_copy)["results"] / "model_comparison.csv").columns


def test_no_jargon_on_channel_manager_pages(demo_copy):
    import re
    _demo_results(demo_copy)
    for module, channel in (("what_to_do", None), ("channel", "Search_Brand"), ("channel", "YouTube_Awareness"),
                            ("experiments", None), ("budget_planner", None), ("overview", None)):
        _, text = _page_text(module, channel)
        assert not re.search(r"\bROI\b|\bModel [1-4]\b", text), (module, channel, re.search(r".{60}(\bROI\b|\bModel [1-4]\b).{60}", text))


def test_a_kept_issue_is_reviewed_not_open(demo_copy):
    at, text = _page_text("data_health")
    tiles = _tiles(at)
    assert tiles["Open issues"] == "0" and tiles["Data status"] == "All good"
    assert "1 reviewed and kept as is" in text


def test_what_to_do_opens_with_one_plain_headline(demo_copy):
    """Marketing review #6: one sentence on top that adds the answers up and names the test that settles most."""
    import pandas as pd
    from src.app.what_to_do import headline
    _demo_results(demo_copy)
    at, text = _page_text("what_to_do")
    assert "The test that would settle the most: Prospecting Broad" in text
    advice = pd.DataFrame({"campaign": ["A_x", "B_y", "C_z"], "verdict": ["keep"] * 3, "spend_share": [0.5, 0.3, 0.2]})
    assert headline(advice, pd.DataFrame(columns=["kind", "channel"])).startswith("Your mix is broadly sound")
    advice["verdict"] = ["grow", "trim", "keep"]
    line = headline(advice, pd.DataFrame(columns=["kind", "channel"]))
    assert line.startswith("One clear opportunity: A x could take more") and "B y brings back less" in line


def test_about_page_explains_the_sample_data_from_its_own_files(demo_copy):
    _, text = _page_text("about")
    assert "made-up shop" in text and "No real business" in text
    assert "CC BY 4.0" in text and "figshare" in text                    # the Conjura licence asks for credit
    assert "$3.00" in text and "$0.94" in text                           # Search Brand: true average vs next $1, from truth.json
    assert "Not shown yet" in text and "Heusch" in text                  # honest about what isn't proven
    assert "Ad spend" in text and "$4." in text                          # totals read from the data (~$4.7M)


def test_overview_points_to_the_about_page_only_for_sample_data(demo_copy):
    import shutil
    from src.core.paths import client_paths
    at = _app().run()
    assert any('href="about?' in m.value for m in at.markdown)
    shutil.rmtree(client_paths(demo_copy)["data"] / "_truth")            # a real client has no answer key
    at = _app().run()
    assert not any('href="about?' in m.value for m in at.markdown)


# ---------------------------------------------------------------- local mode: the Run page (2026-12-20)
def test_local_mode_needs_the_launcher_switch_and_this_pc_only(monkeypatch):
    import streamlit as st
    from src.app import style
    monkeypatch.delenv("TRUEMIX_LOCAL", raising=False)
    monkeypatch.delenv("TRUEMIX_READ_ONLY", raising=False)
    assert not style.local_mode()                                       # plain `streamlit run app.py`
    monkeypatch.setenv("TRUEMIX_LOCAL", "1")
    monkeypatch.setattr(st, "get_option", lambda name: "0.0.0.0")
    assert not style.local_mode()                                       # open to the network: no Run page
    monkeypatch.setattr(st, "get_option", lambda name: "127.0.0.1")
    assert style.local_mode()
    monkeypatch.setenv("TRUEMIX_READ_ONLY", "1")
    assert not style.local_mode()                                       # the online demo never runs anything


def test_launcher_listens_on_this_pc_only_with_protections_on():
    from src.local import command
    cmd = command()
    assert isinstance(cmd, list)                                        # never a shell string
    assert "--server.address=127.0.0.1" in cmd and "--server.enableXsrfProtection=true" in cmd
    assert any(a.startswith("--server.maxUploadSize=") for a in cmd)


def test_run_page_runs_only_the_fixed_refresh_command_one_at_a_time(demo_copy):
    import pytest
    from src.app import run
    cmd = run.refresh_command(demo_copy, what_if=False, force=True)
    assert cmd[1:] == ["-u", "-m", "src.refresh", demo_copy, "--no-what-if", "--force"]
    for bad in ("../demo_test", "demo_test & del *", "not_a_client"):
        with pytest.raises(ValueError):
            run.refresh_command(bad)

    class Busy:                                                          # a run already in progress
        def poll(self):
            return None
    run._RUNS["other"] = {"proc": Busy()}
    try:
        with pytest.raises(RuntimeError, match="already in progress"):
            run.start(demo_copy)
    finally:
        run._RUNS.pop("other")


def test_setup_check_covers_what_a_full_run_needs(demo_copy):
    from src.app import run
    checks = run.setup_checks(demo_copy)
    assert list(checks["check"]) == ["Only this PC can open TrueMix", "Python", "App libraries", "Model 3 (PyMC-Marketing)",
                                     "Model 4 (Google Meridian)", "Free disk space", "Memory", "Your data files", "Data issues"]
    assert set(checks["status"]) <= {"ok", "warn", "fail"}
    assert checks.set_index("check").at["App libraries", "status"] == "ok"
    assert checks.set_index("check").at["Your data files", "status"] == "ok"


def test_run_page_is_locked_outside_local_mode(demo_copy, monkeypatch):
    monkeypatch.delenv("TRUEMIX_LOCAL", raising=False)
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\nfrom src.app.run import page\npage()",
                             default_timeout=60).run()
    assert not at.exception
    assert "only when TrueMix is started on your own PC" in at.info[0].value
    assert not at.button                                               # nothing to press


def _forget_decisions(client):
    """The test copy as if nobody had reviewed its data yet (only the lift-test type confirmations stay)."""
    import json
    from src.core.paths import client_paths
    path = client_paths(client)["rules"]
    rules = [r for r in json.loads(path.read_text()) if r.get("action") == "set_test_type"]
    path.write_text(json.dumps(rules))


def test_waiting_issues_are_listed_with_their_fix_and_clear_errors_left_to_the_automatic_fix(demo_copy):
    from src.data_ops.fixes import pending
    _forget_decisions(demo_copy)
    waiting, clear = pending(demo_copy)
    assert clear == 3                                                   # the 3 identical Meta duplicate rows
    checks = sorted(p["check"] for p in waiting)
    assert "Negative values" in checks and "Missing dates" in checks and checks.count("Spend spikes") == 2


def test_run_page_saves_answers_like_the_command_line(demo_copy, monkeypatch):
    import json
    from src.app import style
    from src.core.paths import client_paths
    from src.data_ops.fixes import pending
    _forget_decisions(demo_copy)
    monkeypatch.setattr(style, "local_mode", lambda: True)
    before = len(pending(demo_copy)[0])
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             f"st = __import__('streamlit')\nst.session_state['client'] = {demo_copy!r}\n"
                             "from src.app.run import page\npage()", default_timeout=120).run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert f"{before} issue(s)" in page and "Suggested fix:" in page
    keep = [b for b in at.button if b.label == "Keep as is"]
    fix = [b for b in at.button if b.label == "Apply the fix"]
    assert len(keep) == before and len(fix) >= 1
    fix[0].click().run()
    at.button(key="keep_0").click().run()
    rules = json.loads(client_paths(demo_copy)["rules"].read_text())
    decided = [r for r in rules if r.get("action") != "set_test_type"]
    assert [r["decision"] for r in decided] == ["approved", "rejected"] and all(r["decided_by"] == "person" for r in decided)
    assert len(pending(demo_copy)[0]) == before - 2
    assert client_paths(demo_copy)["log"].exists()                     # the change log records them too


def test_an_issue_without_an_automatic_fix_can_only_be_kept(demo_copy):
    import pytest
    from src.app import run
    with pytest.raises(ValueError):
        run.decide(demo_copy, {"action": "none", "id": "x"}, "approved")
    with pytest.raises(ValueError):
        run.decide(demo_copy, {"action": "set_value", "id": "x"}, "skipped")


def test_upload_names_are_cleaned_and_only_csv_is_accepted():
    import pytest
    from src.app.run import clean_upload_name
    from src.core.errors import UserError
    assert clean_upload_name("google_ads_export.csv") == "google_ads_export.csv"
    assert clean_upload_name("..\\..\\evil.CSV") == "evil.csv"              # folders stripped: stays in the data folder
    assert clean_upload_name("../x/Meta export (Dec).csv") == "Meta_export_Dec.csv"
    assert clean_upload_name("CON.csv") == "file_CON.csv"                     # a name Windows reserves
    for bad in ("report.xlsx", "data", ".csv", "../.csv"):
        with pytest.raises(UserError):
            clean_upload_name(bad)


def test_an_upload_is_checked_before_it_is_saved(demo_copy):
    from src.app.run import inspect_upload
    from src.core.paths import client_paths
    data = (client_paths(demo_copy)["data"] / "meta_ads_export.csv").read_bytes()
    p = inspect_upload(demo_copy, "Meta export Dec.csv", data)
    assert p["ok"] and p["platform"] == "meta_ads" and p["rows"] > 1000
    assert p["suggest"] == "replace:meta_ads_export.csv"                     # covers all the old file's dates
    recent = b"\n".join(data.splitlines()[:1] + data.splitlines()[-20:])     # only the last few days: add alongside
    assert inspect_upload(demo_copy, "meta_recent.csv", recent)["suggest"] == "add"
    assert "Not recognised" in inspect_upload(demo_copy, "notes.csv", b"a,b\n1,2\n")["problem"]
    assert inspect_upload(demo_copy, "empty.csv", b"")["problem"] == "The file is empty."
    assert not inspect_upload(demo_copy, "sheet.xlsx", data)["ok"]


def test_a_replaced_export_is_kept_as_a_backup_the_loader_never_reads(demo_copy):
    import pytest
    from src.app.run import save_upload
    from src.core.errors import UserError
    from src.core.paths import client_paths
    from src.data_ops.load_data import load_client
    folder = client_paths(demo_copy)["data"]
    data = (folder / "meta_ads_export.csv").read_bytes()
    before = load_client(demo_copy)[0]["ads_daily"].shape
    result = save_upload(demo_copy, "Meta export Dec.csv", data, replace="meta_ads_export.csv")
    assert result["saved"] == folder / "Meta_export_Dec.csv" and not (folder / "meta_ads_export.csv").exists()
    assert len(result["backed_up"]) == 1 and result["backed_up"][0].parent == folder / "_replaced"
    assert load_client(demo_copy)[0]["ads_daily"].shape == before          # same data, read once, backup ignored
    again = save_upload(demo_copy, "Meta_export_Dec.csv", data)              # same name: old copy backed up too
    assert len(again["backed_up"]) == 1 and len(list((folder / "_replaced").glob("*.csv"))) == 2
    with pytest.raises(UserError):
        save_upload(demo_copy, "x.csv", data, replace="../fix_rules.json")
    with pytest.raises(UserError):
        save_upload("no_such_client", "x.csv", data)


def test_run_page_offers_uploads_in_local_mode(demo_copy, monkeypatch):
    from src.app import style
    monkeypatch.setattr(style, "local_mode", lambda: True)
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             f"st = __import__('streamlit')\nst.session_state['client'] = {demo_copy!r}\n"
                             "from src.app.run import page\npage()", default_timeout=120).run()
    assert not at.exception
    assert "Add new data files" in " ".join(m.value for m in at.markdown)


def test_file_instructions_come_from_the_mappings_the_loader_uses():
    from src.app.run import file_guide
    from src.data_ops.load_data import load_mappings
    guide, mappings = file_guide(), load_mappings()
    assert len(guide) == len(mappings)                                       # a new mapping appears automatically
    google = guide[guide["Source"] == "Google Ads"].iloc[0]
    assert "Conv. value" in google["Column headers (exactly as written)"] and google["Dates look like"] == "2026-11-24"
    assert guide.iloc[0]["Source"] == "GA4" and guide.iloc[0]["Needed?"].startswith("Required")


def test_launcher_notices_truemix_already_running():
    import socket
    from src.local import already_running
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        assert already_running(port)
    assert not already_running(port)                                         # closed again: free


# ---------------------------------------------------------------- Ask TrueMix (2026-12-21)
def _demo_campaigns():
    from src.app.ask import _campaigns
    return _campaigns("demo_ecommerce", "revenue")


def test_ask_reads_the_question_then_answers_from_the_results():
    from src.app.ask import respond
    said = respond("demo_ecommerce", "revenue", "point of no return for meta retargeting", _demo_campaigns())
    assert said["text"].startswith("I read this as: **How much more can I spend on Retargeting DPA before it stops")
    assert "Where it stops paying back" in said["text"]
    assert all(o["label"].startswith("Or: ") for o in said["options"])


def test_ask_answers_every_campaign_of_a_platform_and_asks_when_no_channel_is_named():
    from src.app.ask import respond
    said = respond("demo_ecommerce", "revenue", "Did we breakeven in facebook channel ?", _demo_campaigns())
    assert said["text"].startswith("I read this as: **Is each one paying for itself?** (Prospecting Broad and "
                                   "Retargeting DPA")                     # a platform word: every campaign answered
    assert "**Is Prospecting Broad paying for itself?**" in said["text"]
    assert "**Yes, by your lift test.** Your holdout lift test (May 2026) measured $2.57" in said["text"]
    said = respond("demo_ecommerce", "revenue", "how long does it keep working", _demo_campaigns())
    assert "Which channel?" in said["text"] and len(said["options"]) == 7


def test_ask_says_plainly_what_it_cant_answer():
    from src.app.ask import respond
    said = respond("demo_ecommerce", "revenue", "forecast next month revenue", _demo_campaigns())
    assert said["text"].startswith("Sales forecasts aren't built yet.") and said["options"]
    said = respond("demo_ecommerce", "revenue", "hello there", _demo_campaigns())
    assert said["text"].startswith("I couldn't match that") and said["options"]


def test_ask_page_chat_and_buttons():
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.ask import page\npage()", default_timeout=60).run()
    assert not at.exception
    examples = [b for b in at.button if b.key and b.key.startswith("ask_example_")]
    assert len(examples) == 6
    at.chat_input[0].set_value("what's the roi on brand search").run()
    assert not at.exception
    said = [m for m in at.chat_message]
    assert len(said) == 2 and said[0].name == "user"
    text = " ".join(md.value for md in said[1].markdown)
    assert "What does each $1 on Search Brand bring back?" in text and "$3.44" in text   # the lift test is quoted
    follow = [b for b in at.button if b.key and b.key.startswith("ask_opt_")]
    if follow:
        follow[0].click().run()
        assert not at.exception and len(at.chat_message) == 4
    at.selectbox(key="ask_pick").set_value("baseline").run()
    at.button(key="ask_pick_go").click().run()
    assert not at.exception
    assert "would happen without the ads" in " ".join(md.value for md in at.chat_message[-1].markdown)


def test_ask_is_in_the_menu():
    from src.core.paths import PROJECT_ROOT
    assert '"ask", ask, "Ask TrueMix"' in (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")


def test_channel_detail_answers_questions_about_its_channel(demo_copy):
    _demo_results(demo_copy)
    at = _channel("Search_Brand").run()
    assert not at.exception
    from src.app.ask import channel_question_ids
    assert at.selectbox(key="channel_ask_q").options[0] == "Should I spend more or less on Search Brand?"
    assert len(at.selectbox(key="channel_ask_q").options) == len(channel_question_ids()) == 10
    at.selectbox(key="channel_ask_q").set_value("carry_over").run()
    assert not at.exception
    assert "half of their effect has faded" in " ".join(m.value for m in at.markdown)


def test_ask_picker_starts_with_what_the_question_is_about():
    """Choose the channel first (always usable); the question list then shows the questions that fit, named."""
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.ask import page\npage()", default_timeout=60).run()
    about = at.selectbox(key="ask_pick_channel")
    assert not about.disabled and about.options[0] == "Your business as a whole"
    assert "Which channels are worth it?" in at.selectbox(key="ask_pick").options
    about.set_value("Retargeting_DPA").run()
    options = at.selectbox(key="ask_pick").options
    assert "How much more can I spend on Retargeting DPA before it stops paying back?" in options
    assert not any("worth it" in o for o in options)                     # business questions left out
    at.selectbox(key="ask_pick").set_value("pays_back").run()
    at.button(key="ask_pick_go").click().run()
    assert not at.exception
    assert "Is Retargeting DPA paying for itself?" in " ".join(m.value for m in at.chat_message[-1].markdown)


def test_every_role_lists_real_pages_and_analysts_see_everything():
    import re
    from src.app import style
    from src.core.paths import PROJECT_ROOT
    paths = set(re.findall(r'\("[^"]+", "([a-z-]+)", \w+, "', (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")))
    assert {"overview", "what-to-do", "run", "about"} <= paths
    for role in style.ROLES:
        assert style.ROLE_HOME[role] in paths
        shown = style.ROLE_PAGES[role]
        assert shown is None or (set(shown) <= paths and style.ROLE_HOME[role] in shown)
    assert style.ROLE_PAGES["Analyst"] is None and style.DEFAULT_ROLE == "Executive"


def test_links_inside_the_app_keep_the_client_and_the_view(demo_copy):
    at = AppTest.from_string("import streamlit as st\nfrom src.app import style\n"
                             "st.session_state['client'] = 'demo_test'\nst.session_state['role'] = 'Executive'\n"
                             "st.markdown(style.linked('x', 'what-to-do'))\n"
                             "st.markdown(style.linked('y', style.channel_link('demo_test', 'Search_Brand')))").run()
    assert 'href="what-to-do?client=demo_test&amp;role=Executive"' in at.markdown[0].value
    assert 'channel?client=demo_test&amp;channel=Search_Brand&amp;role=Executive' in at.markdown[1].value


def test_every_page_keeps_its_own_address_in_every_view():
    """Marketing review 2026-12-23 #1: a role's home page used to lose its address ("Page not found")."""
    import json
    paths = ["overview", "what-to-do", "ask", "channel", "accuracy", "experiments", "budget-planner",
             "data-preparation", "data-health", "settings", "open", "about", "run"]
    script = ("import json, streamlit as st\nfrom src.app import style\nout = {}\n"
              f"pages = [('Insights', p, (lambda: None), p.title(), ':material/info:') for p in {paths!r}]\n"
              "for role in style.ROLES:\n"
              "    for show_all in (False, True):\n"
              "        menu, _ = style.build_menu(pages, role, show_all)\n"
              "        out[f'{role}|{show_all}'] = [(p.url_path, p.visibility) for g in menu.values() for p in g]\n"
              "st.text(json.dumps(out))\n")
    at = AppTest.from_string(script).run()
    assert not at.exception
    for view, pages in json.loads(at.text[0].value).items():
        assert {u for u, _ in pages} == set(paths) | {""}, view          # each page by its own name
        assert [v for u, v in pages if u == ""] == ["hidden"], view       # the bare address: only the hidden start page
