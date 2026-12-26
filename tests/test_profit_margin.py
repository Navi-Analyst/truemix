"""Profit margin: break-even = $1 / margin, used by the comparison, the channel advice, the
settings page and the budget planner (without a margin, break-even stays $1 back per $1)."""

import json
import shutil

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.core import paths
from src.core.errors import UserError
from src.core.profiles import break_even, profit_margin
from src.measurement import trust

DEMO_RESULTS = paths.PROJECT_ROOT / "clients" / "demo_ecommerce" / "results"


def _demo_results(client):
    for f in DEMO_RESULTS.glob("*.csv"):
        shutil.copy(f, paths.client_paths(client)["results"] / f.name)
    return client


def _set(client, **settings):
    path = paths.client_paths(client)["root"] / "settings.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    path.write_text(json.dumps(old | settings))


def test_break_even_follows_the_margin(demo_copy):
    assert profit_margin(demo_copy) is None
    assert break_even(demo_copy)["value"] == 1.0 and "no profit margin set" in break_even(demo_copy)["text"]
    _set(demo_copy, profit_margin=0.4)
    be = break_even(demo_copy)
    assert be["value"] == pytest.approx(2.5) and "40% profit margin" in be["text"]
    assert break_even(demo_copy, "transactions")["value"] is None          # orders aren't money


@pytest.mark.parametrize("bad", [0, 1.5, -0.2, "forty"])
def test_a_wrong_margin_gets_a_plain_message(demo_copy, bad):
    _set(demo_copy, profit_margin=bad)
    with pytest.raises(UserError, match="profit_margin"):
        profit_margin(demo_copy)


def test_a_margin_raises_the_bar_in_the_comparison_and_the_advice(demo_copy):
    client = _demo_results(demo_copy)
    _set(client, model3_run="standard")                                    # the demo's frozen run setting
    before = trust.run(client, what_if=False, say=lambda *_: None)["advice"].set_index("campaign")
    _set(client, profit_margin=0.5)
    after = trust.run(client, what_if=False, say=lambda *_: None)["advice"].set_index("campaign")
    comparison = pd.read_csv(paths.client_paths(client)["results"] / "model_comparison.csv")
    assert (comparison.loc[comparison["target"] == "revenue", "break_even"] == 2.0).all()
    assert before.loc["Search_NonBrand", "verdict"] == "grow"               # pays back at $1 ...
    assert after.loc["Search_NonBrand", "verdict"] != "grow"                # ... but not surely at $2
    assert (after["verdict"] == "trim").sum() > (before["verdict"] == "trim").sum()
    assert "$2.00 (your break-even)" in " ".join(after["why"])


def test_settings_page_saves_the_margin_and_shows_the_break_even(demo_copy):
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             "from src.app.settings import page\npage()", default_timeout=60).run()
    assert not at.exception and at.title[0].value == "Business settings"
    at.toggle[0].set_value(True).run()
    at.number_input[0].set_value(40).run()
    at.button[0].click().run()
    assert not at.exception
    assert profit_margin(demo_copy) == pytest.approx(0.4)
    assert any("$2.50 back per $1" in m.value for m in at.markdown)
    at.toggle[0].set_value(False).run()
    at.button[0].click().run()
    assert profit_margin(demo_copy) is None                                 # switching it off removes it


def test_budget_planner_shows_profit_only_when_a_margin_is_set(demo_copy):
    client = _demo_results(demo_copy)
    def planner():                                   # the Marketer view opens on "Shift" (executives on "Cut budget")
        at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                                 "from src.app.budget_planner import page\npage()", default_timeout=60)
        at.session_state["role"] = "Marketer"
        return at.run()
    at = planner()
    assert not at.exception and not any("Profit:" in m.value for m in at.markdown)
    _set(client, profit_margin=0.4, model3_run="standard")
    trust.run(client, what_if=False, say=lambda *_: None)                  # advice at $2.50 break-even
    at = planner()
    assert not at.exception
    assert any("Profit:" in m.value and "40% margin" in m.value for m in at.markdown)
    # a campaign the plan grows while What to do says "trim" is explained, not left looking contradictory
    assert any("suggests trimming" in i.value and "among the better places" in i.value for i in at.info)
