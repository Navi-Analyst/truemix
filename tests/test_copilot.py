"""AI explanations (option A, templates): the design's rules as tests (docs/designs/2026-12-20-ai-explanations-design.md)."""

import re
import shutil

import pandas as pd
import pytest

import src.core.paths as paths
from src.copilot.explain import channel_facts, check_numbers, why_advice
from src.core.models import counted
from src.core.tables import load_table


@pytest.fixture
def demo_copy(demo_copy):
    """The demo copy plus every saved demo result (explanations only read results)."""
    for f in (paths.PROJECT_ROOT / "clients" / "demo_ecommerce" / "results").glob("*.csv"):
        shutil.copy(f, paths.client_paths(demo_copy)["results"] / f.name)
    settings = paths.PROJECT_ROOT / "clients" / "demo_ecommerce" / "settings.json"
    if settings.exists():                         # the demo's profit margin (break-even $2.00), as its advice used
        shutil.copy(settings, paths.client_paths(demo_copy)["root"] / "settings.json")
    return demo_copy


def _all(client):
    advice = load_table(client, "channel_advice")
    advice = advice[advice["target"] == "revenue"]
    for _, a in advice.iterrows():
        f = channel_facts(client, a["campaign"], "revenue")
        yield a, f, why_advice(f)


def test_explanations_use_only_numbers_from_the_facts_sheet(demo_copy):
    for _, f, text in _all(demo_copy):
        assert check_numbers(text, f) == [], (f["channel"], check_numbers(text, f))


def test_number_check_catches_an_invented_number(demo_copy):
    f = channel_facts(demo_copy, "Search_Brand", "revenue")
    assert check_numbers("Each extra $1 brings back $4.87, a 35% jump.", f) == ["$4.87", "35%"]
    assert check_numbers(f"Each extra $1 brings back about {f['next_middle']} (90% range).", f) == []


def test_explanation_never_contradicts_the_advice(demo_copy):
    for a, _, text in _all(demo_copy):
        assert text.startswith(f"**{a['headline']}**")
        others = {"Room to grow", "Keep as is", "Consider trimming", "Don't move money yet"} - {a["headline"].split(":")[0]}
        assert not any(o in text for o in others if not a["headline"].startswith(o)), a["campaign"]


def test_explanation_says_how_sure_and_what_would_settle_it(demo_copy):
    for a, f, text in _all(demo_copy):
        assert "**How sure we are:**" in text
        if f["light"] != "green":
            assert "**What would settle it:**" in text, a["campaign"]


def test_channel_manager_wording(demo_copy):
    for _, _, text in _all(demo_copy):
        assert not re.search(r"\bROI\b|Model \d|posterior|adstock|saturation", text)
        assert "$-" not in text and "'s own report" not in text.replace("s's own", "")


def test_lift_test_and_who_learned_from_it(demo_copy):
    text = why_advice(channel_facts(demo_copy, "Search_Brand", "revenue"))
    assert "lift test (Mar 2026)** measured $3.44" in text and "PyMC-Marketing and Google Meridian learned from it" in text
    assert "without lift test" not in text                     # check-only runs don't speak in explanations


def test_no_advice_yet_gives_a_plain_message(demo_copy):
    assert channel_facts(demo_copy, "No_Such_Channel", "revenue") is None
    assert "run the models first" in why_advice(None)


def test_check_runs_count_only_when_their_calibrated_model_is_missing():
    assert counted(["regression", "pymc_mmm", "pymc_mmm_uncalibrated"]) == ["regression", "pymc_mmm"]
    assert counted(["regression", "pymc_mmm_uncalibrated"]) == ["regression", "pymc_mmm_uncalibrated"]
    assert counted(["meridian_mmm", "meridian_mmm_uncalibrated", "ridge"]) == ["meridian_mmm", "ridge"]


# ---------------------------------------------------------------- break-even and saturation (curves.py, answers.py)
def _curve(f, top=3000, n=301):
    import numpy as np
    s = np.linspace(0, top, n)
    return pd.DataFrame({"spend": s, "contribution": f(s)})


def test_break_even_and_saturation_points_on_curves_with_a_known_answer():
    from src.copilot.curves import limits
    a, h = 4000.0, 1000.0                                  # concave curve: next $1 = a*h/(s+h)^2, 4.00 at zero spend
    L = limits(_curve(lambda s: a * s / (s + h)), today=500, break_even=2.0)
    assert not L["straight"] and abs(L["break_even"] - (h * (2 ** 0.5) - h)) < 15    # a*h/(s+h)^2 = 2 -> s = 414
    assert abs(L["saturation"] - (h * (10 ** 0.5) - h)) < 25                         # a tenth of 4.00 -> s = 2162
    assert abs(L["next_today"] - a * h / (500 + h) ** 2) < 0.02

    straight = limits(_curve(lambda s: 1.5 * s), today=500, break_even=2.0)
    assert straight["straight"] and straight["break_even"] is None and straight["saturation"] is None
    assert limits(_curve(lambda s: 1.5 * s + 1e-9 * s ** 2), today=500, break_even=2.0)["straight"]

    assert limits(_curve(lambda s: a * s / (s + h)), today=500, break_even=5.0)["break_even"] == "never"
    assert limits(_curve(lambda s: a * s / (s + h), top=300), today=100, break_even=2.0)["break_even"] == "beyond"


def test_s_shaped_curve_uses_the_last_crossing():
    """An S-curve's next $1 rises, then falls: the break-even point is where it falls below for good."""
    import numpy as np
    from src.copilot.curves import limits, steepness
    hill = lambda s: 6000 * s ** 2 / (s ** 2 + 1000 ** 2)
    L = limits(_curve(hill), today=800, break_even=2.0)
    mid, d = steepness(_curve(hill))
    assert d[0] < 2.0 and isinstance(L["break_even"], float)
    assert (d[mid > L["break_even"] + 15] < 2.0).all() and np.interp(L["break_even"] - 15, mid, d) >= 2.0


def test_limit_answers_use_only_facts_and_follow_the_advice(demo_copy):
    from src.copilot.answers import answer
    advice = load_table(demo_copy, "channel_advice")
    for _, a in advice[advice["target"] == "revenue"].iterrows():
        for q in ("break_even", "saturation"):
            text, facts = answer(demo_copy, q, a["campaign"], "revenue")      # raises if a number isn't in the facts
            assert text.startswith(f"**{facts['channel']}: you spend about")
            assert not re.search(r"\bROI\b|Model \d|posterior|adstock|Hill", text)
            assert "The Simple baseline draws a straight line" in text      # the straight-line model is explained
            if q == "break_even":
                assert f"**{a['headline']}**" in text                       # points back to the advice, never against it
            if any(r[f"{q}_beyond_seen"] for r in facts["limits"]):
                assert "the models' guesses" in text


def test_search_brand_limits_on_the_demo(demo_copy):
    from src.copilot.answers import answer
    text, facts = answer(demo_copy, "break_even", "Search_Brand", "revenue")
    assert "every model puts this point at or below today's spend" in text
    text, _ = answer(demo_copy, "saturation", "Search_Brand", "revenue")
    assert "PyMC-Marketing: about" in text and "close to its limit" in text


def test_planner_and_explanations_share_one_spend_level():
    from src.core import spend
    from src.planning import optimizer
    assert optimizer.spend_today_and_seen is spend.spend_today_and_seen and optimizer.RECENT_DAYS == spend.RECENT_DAYS


def test_every_channel_question_is_answered_for_every_channel(demo_copy):
    """9 questions x 7 channels: each answer passes the number check (answer() raises otherwise), keeps the
    channel manager's wording, and never names a different advice than What to do."""
    from src.copilot.answers import ANSWERS, answer
    from src.copilot.understand import load_glossary
    channel_questions = [q["id"] for q in load_glossary()["questions"] if q["level"] == "channel"]
    assert set(channel_questions) <= set(ANSWERS)                         # every channel question has an answer
    advice = load_table(demo_copy, "channel_advice")
    headlines = set(advice["headline"])
    for _, a in advice[advice["target"] == "revenue"].iterrows():
        for q in channel_questions:
            text, facts = answer(demo_copy, q, a["campaign"], "revenue")
            assert text and facts, (q, a["campaign"])
            assert not re.search(r"\bROI\b|Model \d|posterior|adstock|Hill|\$-", text), (q, a["campaign"])
            for other in headlines - {a["headline"]}:
                assert f"**{other}**" not in text, (q, a["campaign"])


def test_test_answer_states_cost_and_what_it_settles(demo_copy):
    from src.copilot.answers import answer
    text, _ = answer(demo_copy, "next_test", "Prospecting_Broad", "revenue")
    assert text.startswith("**A holdout test,") and "less ad spend" in text and "sales expected to fall by" in text
    assert "what the channel earns overall" in text and "after the test, roughly" in text


def test_contribution_flags_big_disagreement(demo_copy):
    from src.copilot.answers import answer
    text, facts = answer(demo_copy, "contribution", "Search_Brand", "revenue")
    amounts = [r["_monthly"] for r in facts["contribution"]]
    assert ("disagree a lot" in text) == (max(amounts) > 2 * min(amounts))


def test_every_business_question_is_answered(demo_copy):
    """The business questions: each answered from saved results, number-checked, channel-manager wording."""
    from src.copilot.answers import ANSWERS, answer
    from src.copilot.understand import load_glossary
    business = [q["id"] for q in load_glossary()["questions"] if q["level"] == "business"]
    assert set(business) <= set(ANSWERS)
    for q in business:
        text, facts = answer(demo_copy, q)
        assert text and facts, q
        assert not re.search(r"\bROI\b|Model \d|posterior|adstock|Hill|\$-", text), q


def test_extra_budget_never_suggests_a_split(demo_copy):
    """Owner's rule (2026-12-16): the planner starts from an even spread; the answer names safe channels only."""
    from src.copilot.answers import answer
    text, _ = answer(demo_copy, "extra_budget")
    assert "doesn't pick a split" in text and "even spread" in text
    assert "No channel is clearly above your break-even" in text          # demo: no channel says "room to grow"


def test_ranking_claims_an_order_only_where_every_model_agrees(demo_copy):
    from src.copilot.answers import answer
    text, f = answer(demo_copy, "ranking")
    by_name = {c["channel"]: c for c in f["ranked"]}
    for a, b in f["clear"]:
        assert by_name[a]["_next_lo"] > by_name[b]["_next_hi"]
        assert f"{a} ahead of {b}" in text or f["clear"].index((a, b)) >= 5


def test_revenue_split_and_promotions_add_up(demo_copy):
    from src.copilot.answers import answer
    _, f = answer(demo_copy, "baseline")
    for r in f["split"]:
        assert abs(r["_baseline"] + r["_promotions"] + r["_ads"] - 1) < 0.01
    text, _ = answer(demo_copy, "promotions")
    assert "Black Friday" in text and "sale days" in text


def test_definitions_come_from_the_dictionary(demo_copy):
    from src.copilot.answers import answer
    text, _ = answer(demo_copy, "define", term="carry_over")
    assert text.startswith("**Carry-over (adstock):**")
    text, _ = answer(demo_copy, "define", term="average_return")
    assert "ROAS counts every sale" in text                              # the ROAS note travels with the definition
    assert "isn't in TrueMix's dictionary" in answer(demo_copy, "define", term="nonsense")[0]


def test_paying_for_itself_compares_the_average_return_with_break_even(demo_copy):
    """'Did we break even?' = the money already spent vs break-even; a holdout lift test, when there is one, leads."""
    from src.copilot.answers import answer
    brand, f = answer(demo_copy, "pays_back", "Search_Brand")
    assert f["pays_back"] == "unclear" and brand.count("below break-even") == 2    # the models split...
    assert "**Yes, by your lift test.**" in brand                                  # ...the test settles it
    youtube, f = answer(demo_copy, "pays_back", "YouTube_Awareness")
    assert f["pays_back"] == "probably not" and f["test_says"] is None
    assert youtube.count("**Probably not.**") == 1 and "That is the money already spent." in youtube
