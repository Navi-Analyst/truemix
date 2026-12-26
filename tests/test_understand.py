"""The marketing dictionary and the question matcher (config/glossary.json, src/copilot/understand.py).
Real-world phrasings must land on the right question and channel; add a line here whenever one doesn't."""

import pytest

from src.copilot.understand import fill, load_glossary, normalize, understand

DEMO = {"Search_Brand": "google_ads", "Search_NonBrand": "google_ads", "PMax_Shopping": "google_ads",
        "YouTube_Awareness": "google_ads", "Prospecting_Broad": "meta_ads", "Retargeting_DPA": "meta_ads",
        "Awareness_Spark": "tiktok_ads"}
META = ["Prospecting_Broad", "Retargeting_DPA"]

PHRASINGS = [
    ("what's the roi on brand search", "return", ["Search_Brand"]),
    ("how much more can I put into youtube before it saturates", "saturation", ["YouTube_Awareness"]),
    ("how much more can I spend on branded before it stops paying back", "break_even", ["Search_Brand"]),
    ("point of no return for meta retargeting", "break_even", ["Retargeting_DPA"]),
    ("is facebook over claiming", "platform_claim", META),
    ("is the ROAS meta reports real?", "platform_claim", META),
    ("should we scale tiktok", "advice", ["Awareness_Spark"]),
    ("why is pmax trim", "why", ["PMax_Shopping"]),
    ("how long does youtube keep working", "carry_over", ["YouTube_Awareness"]),
    ("what's adstock", "define", []),
    ("what would we lose if we paused retargeting", "contribution", ["Retargeting_DPA"]),
    ("where should I put an extra 10k", "extra_budget", []),
    ("which channel is the best", "ranking", []),
    ("how much revenue is organic", "baseline", []),
    ("did black friday work", "promotions", []),
    ("can I trust the numbers", "trust", []),
    ("any data issues", "data_quality", []),
    ("what test should we run on search nonbrand", "next_test", ["Search_NonBrand"]),
    ("what's the cpa for google shopping", "return", ["PMax_Shopping"]),
    ("marginal roas brand", "return", ["Search_Brand"]),
    ("mroi of yt", "return", ["YouTube_Awareness"]),
    ("what's the iROAS on generic search", "return", ["Search_NonBrand"]),
    ("what happened since last refresh", "changes", []),
    ("search brand", "advice", ["Search_Brand"]),
    ("when does PPC brand plateau", "saturation", ["Search_Brand"]),
    ("does remarketing deteriorate if we push it", "saturation", ["Retargeting_DPA"]),
    ("Did we breakeven in facebook channel ?", "pays_back", META),          # the owner's own phrasing, 2026-12-21
    ("did we break even on brand search", "pays_back", ["Search_Brand"]),
    ("is tiktok making money", "pays_back", ["Awareness_Spark"]),
    ("is youtube profitable", "pays_back", ["YouTube_Awareness"]),
    ("are we losing money on pmax", "pays_back", ["PMax_Shopping"]),
    ("How much more can I spend in facebook ?", "break_even", META),        # the owner's own phrasing, 2026-12-21
    ("how much more can we spend on youtube", "break_even", ["YouTube_Awareness"]),
]


@pytest.mark.parametrize("asked, question, channels", PHRASINGS)
def test_everyday_phrasings_find_the_right_question_and_channel(asked, question, channels):
    r = understand(asked, DEMO)
    assert r["questions"] and r["questions"][0]["id"] == question, (asked, r["questions"])
    assert sorted(r["channels"]) == sorted(channels), (asked, r["channels"])


def test_topics_we_cant_answer_say_so_instead_of_guessing():
    for asked, word in (("forecast next month revenue", "forecasts"), ("what keywords should I bid on", "keyword"),
                        ("which creatives work best", "creatives"), ("what is our customer lifetime value", "lifetime")):
        r = understand(asked, DEMO)
        assert r["not_yet"] and word in r["not_yet"], asked
        assert all(q["score"] >= 3 for q in r["questions"]), asked


def test_a_word_inside_a_longer_term_isnt_read_twice():
    r = understand("what's the cost per acquisition", DEMO)           # 'acquisition' is not the prospecting campaign
    assert r["channels"] == [] and [q["id"] for q in r["questions"]] == ["define", "return"]
    r = understand("is brand lift worth testing on youtube", DEMO)     # 'brand' here is a test type, not Search Brand
    assert r["channels"] == ["YouTube_Awareness"]


def test_unknown_question_gives_no_answer():
    assert understand("hello there", DEMO)["questions"] == []


def test_the_question_shown_names_the_channel_or_term():
    assert fill("Should I spend more or less on {channel}?", "Search_Brand") == "Should I spend more or less on Search Brand?"
    assert fill("What does '{term}' mean?", term="carry_over") == "What does 'Carry-over (adstock)' mean?"


def test_the_dictionary_is_consistent():
    g = load_glossary()
    concepts = g["concepts"]
    for key, c in concepts.items():
        assert c["label"] and c["means"] and c["terms"], key
    meanings = {}
    for key, c in concepts.items():
        for t in c["terms"]:
            meanings.setdefault(normalize(t), set()).add(key)
    assert {t: m for t, m in meanings.items() if len(m) > 1} == {}       # one meaning per term
    for q in g["questions"]:
        assert set(q["concepts"]) <= set(concepts), q["id"]
        assert q["level"] in ("channel", "business", "term")
    owners = {}
    for kind in ("platform", "word"):
        for key, names in g["channels"][kind].items():
            for a in names:
                owners.setdefault(normalize(a), set()).add(key)
    assert {a: o for a, o in owners.items() if len(o) > 1} == {}         # one channel per nickname
