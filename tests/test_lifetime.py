"""Value of a new customer (src/core/lifetime.py, config/business_types.json, Business settings card)."""

import json

import pytest
from streamlit.testing.v1 import AppTest

from src.core.lifetime import FORMULAS, business_types, defaults, saved, value, years_factor


def test_years_in_todays_dollars():
    assert years_factor(3, 0) == 3
    assert years_factor(1, 8) == pytest.approx(1 / 1.08)
    assert years_factor(3, 8) == pytest.approx(1 / 1.08 + 1 / 1.08 ** 2 + 1 / 1.08 ** 3)
    assert years_factor(0, 8) == 0


@pytest.mark.parametrize("kind, inputs, expected", [
    ("shop_once", {"order_value": 80, "margin": 50}, 40),
    ("shop_repeat", {"order_value": 100, "margin": 40, "orders_per_year": 2, "years": 3, "discount": 0}, 240),
    ("subscription", {"monthly_price": 30, "margin": 70, "months": 24, "discount": 0}, 504),
    # interest 15,000 x 55% x (12% - 5%) = 577.5 a year, less 100 servicing, for 3 years; + 300 fees - 4% losses (600)
    ("loans", {"amount": 15000, "rate": 12, "funding": 5, "balance_share": 55, "years": 3, "loss": 4, "fees": 300,
               "servicing": 100, "discount": 0}, 3 * 477.5 + 300 - 600),
    # interest 3,000 x (22 - 5 - 4)% = 390, interchange 12,000 x 0.8% = 96, - 60 servicing: 426 a year for 5 years
    ("cards", {"balance": 3000, "rate": 22, "funding": 5, "loss": 4, "spend": 12000, "interchange": 1.8,
               "rewards": 1.0, "annual_fee": 0, "servicing": 60, "years": 5, "discount": 0}, 5 * 426),
    ("insurance", {"premium": 1200, "claims": 65, "expenses": 20, "years": 4, "discount": 0}, 4 * 180),
])
def test_lifetime_profit_by_business_type(kind, inputs, expected):
    assert value(kind, inputs)["middle"] == pytest.approx(expected)


def test_the_range_is_cautious_below_and_hopeful_above():
    for kind in FORMULAS:
        v = value(kind)
        assert v["low"] <= v["middle"] <= v["high"]
    v = value("subscription", {"monthly_price": 10, "margin": 100, "months": 12, "discount": 0})
    assert (v["low"], v["high"]) == pytest.approx((90, 150))                 # 9 or 15 months
    ins = value("insurance", {"premium": 1000, "claims": 70, "expenses": 20, "years": 1, "discount": 0})
    assert ins["middle"] == pytest.approx(100) and ins["low"] == pytest.approx(-56.25)   # claims 87.5%: loses money


def test_config_and_code_match():
    types = business_types()["types"]
    assert set(types) == set(FORMULAS)
    for kind, spec in types.items():
        assert spec["label"] and spec["customer"]
        keys = [i["key"] for i in spec["inputs"]]
        assert len(keys) == len(set(keys))
        for i in spec["inputs"]:
            assert i.get("min", 0) <= i["default"] <= i.get("max", 1e9), (kind, i["key"])
            assert i.get("role") in (None, "stay", "loss")
        value(kind, defaults(kind))                                             # every input the formula needs exists


def test_saved_settings_are_read_safely():
    assert saved({}) is None and saved({"lifetime_value": {"type": "nonsense"}}) is None
    got = saved({"lifetime_value": {"type": "cards", "inputs": {"balance": 5000}}})
    assert got["inputs"]["balance"] == 5000 and got["inputs"]["rate"] == defaults("cards")["rate"]


def _settings_page():
    return AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                               "from src.app.settings import page\npage()", default_timeout=60)


def test_settings_page_calculates_and_saves(demo_copy, monkeypatch):
    monkeypatch.delenv("TRUEMIX_READ_ONLY", raising=False)
    from src.core.paths import client_paths
    at = _settings_page()
    at.session_state["client"] = demo_copy
    at.run()
    assert not at.exception
    at.selectbox(key=f"lv_type_{demo_copy}").set_value("cards").run()
    page = " ".join(m.value for m in at.markdown)
    assert "Lifetime profit of one new active card: $1,701" in page and "cautious $1,241" in page
    at.number_input(key=f"lv_{demo_copy}_cards_years").set_value(3).run()
    assert "Lifetime profit of one new active card: $1,098" in " ".join(m.value for m in at.markdown)
    at.button(key=f"lv_save_{demo_copy}").click().run()
    stored = json.loads((client_paths(demo_copy)["root"] / "settings.json").read_text())["lifetime_value"]
    assert stored["type"] == "cards" and stored["inputs"]["years"] == 3
    again = _settings_page()
    again.session_state["client"] = demo_copy
    again.run()
    assert again.selectbox(key=f"lv_type_{demo_copy}").value == "cards"          # the saved answers come back
    assert again.number_input(key=f"lv_{demo_copy}_cards_years").value == 3


def test_online_demo_shows_the_calculator_without_saving(monkeypatch):
    monkeypatch.setenv("TRUEMIX_READ_ONLY", "1")
    at = _settings_page().run()
    assert not at.exception
    assert not [b for b in at.button if b.key and b.key.startswith("lv_save_")]
    at.selectbox(key="lv_type_demo_ecommerce").set_value("insurance").run()
    assert not at.exception and "Lifetime profit of one new policy" in " ".join(m.value for m in at.markdown)
