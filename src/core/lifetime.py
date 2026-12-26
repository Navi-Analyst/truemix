"""
lifetime.py: what one new customer is worth, by business type (the "Value of a new customer" calculator).

For a shop where most orders are one-offs, break-even is $1 / profit margin on the sale. Subscriptions, loans,
cards and insurance earn over years, so what matters is the **lifetime profit of a new customer**: the most you
can spend to win one before they stop paying for themselves (their break-even cost per new customer).

The business types, their questions and example values are in config/business_types.json; the arithmetic is
here. Profit that arrives in later years is discounted (a dollar next year is worth less than one today), and
every answer comes with a cautious and a hopeful case (customers stay 25% shorter / longer; losses or claims
25% higher / lower), because a lifetime value is itself a forecast.

Saved per client in settings.json -> "lifetime_value" {"type", "inputs"}. Today TrueMix's models measure
revenue or orders, so this is shown alongside the advice; models on new customers (CRM data) are Phase 2.
"""

import json
from functools import lru_cache

from src.core.paths import PROJECT_ROOT

TYPES_FILE = PROJECT_ROOT / "config" / "business_types.json"


@lru_cache(maxsize=1)
def business_types():
    return json.loads(TYPES_FILE.read_text(encoding="utf-8"))


def defaults(kind):
    return {i["key"]: i["default"] for i in business_types()["types"][kind]["inputs"]}


def years_factor(years, discount_pct):
    """How many 'today dollars' a steady $1 a year for `years` years is worth (profit arriving through the year)."""
    r = discount_pct / 100
    if years <= 0:
        return 0.0
    if r == 0:
        return years
    return (1 - (1 + r) ** -years) / r


def _shop_once(x):
    per = x["order_value"] * x["margin"] / 100
    return per, [("Profit per order", per)], None


def _shop_repeat(x):
    yearly = x["order_value"] * x["margin"] / 100 * x["orders_per_year"]
    return yearly * years_factor(x["years"], x["discount"]), [("Profit per year", yearly)], (x["years"], "years")


def _subscription(x):
    yearly = x["monthly_price"] * x["margin"] / 100 * 12
    years = x["months"] / 12
    return yearly * years_factor(years, x["discount"]), [("Profit per year", yearly)], (x["months"], "months")


def _loans(x):
    interest = x["amount"] * x["balance_share"] / 100 * (x["rate"] - x["funding"]) / 100
    yearly = interest - x["servicing"]
    losses = x["amount"] * x["loss"] / 100
    lifetime = x["fees"] + yearly * years_factor(x["years"], x["discount"]) - losses
    return lifetime, [("Interest after your cost of funds, per year", interest), ("Servicing, per year", -x["servicing"]),
                      ("Fees at the start", x["fees"]), ("Credit losses over the loan's life", -losses)], (x["years"], "years")


def _cards(x):
    interest = x["balance"] * (x["rate"] - x["funding"] - x["loss"]) / 100
    spending = x["spend"] * (x["interchange"] - x["rewards"]) / 100
    yearly = interest + spending + x["annual_fee"] - x["servicing"]
    return yearly * years_factor(x["years"], x["discount"]), [
        ("Interest after cost of funds and credit losses, per year", interest),
        ("Interchange after rewards, per year", spending), ("Annual fee", x["annual_fee"]),
        ("Servicing, per year", -x["servicing"])], (x["years"], "years")


def _insurance(x):
    yearly = x["premium"] * (100 - x["claims"] - x["expenses"]) / 100
    return yearly * years_factor(x["years"], x["discount"]), [("Profit per year (premium after claims and running costs)", yearly)], \
        (x["years"], "years")


FORMULAS = {"shop_once": _shop_once, "shop_repeat": _shop_repeat, "subscription": _subscription,
            "loans": _loans, "cards": _cards, "insurance": _insurance}


def _vary(kind, inputs, direction):
    """The cautious (direction -1) or hopeful (+1) case: the uncertain inputs moved by the config's shares."""
    spread = business_types()["range"]
    out = dict(inputs)
    for spec in business_types()["types"][kind]["inputs"]:
        role = spec.get("role")
        if role == "stay":
            out[spec["key"]] = inputs[spec["key"]] * (1 + direction * spread["stay"])
        elif role == "loss":
            out[spec["key"]] = inputs[spec["key"]] * (1 - direction * spread["loss"])
    return out


def value(kind, inputs=None):
    """What one new customer is worth: {"middle", "low", "high", "parts", "stay"}. All in today's dollars;
    the middle is also the break-even cost per new customer (spend more than that to win one and it never pays
    back)."""
    if kind not in FORMULAS:
        raise ValueError(f"Unknown business type '{kind}'")
    x = {**defaults(kind), **(inputs or {})}
    middle, parts, stay = FORMULAS[kind](x)
    low, high = FORMULAS[kind](_vary(kind, x, -1))[0], FORMULAS[kind](_vary(kind, x, +1))[0]
    return {"middle": middle, "low": min(low, high), "high": max(low, high), "parts": parts, "stay": stay,
            "customer": business_types()["types"][kind]["customer"]}


def saved(settings):
    """The client's saved calculator ({"type", "inputs"}) from settings.json, or None."""
    lv = settings.get("lifetime_value")
    if not isinstance(lv, dict) or lv.get("type") not in FORMULAS:
        return None
    return {"type": lv["type"], "inputs": {**defaults(lv["type"]), **(lv.get("inputs") or {})}}
