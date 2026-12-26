"""
settings.py: the dashboard's "Business settings" page (set up once, usually by the analytics team).

Today: the profit margin, which sets the break-even return ($1 / margin; 40% -> $2.50 back per $1), and
"Value of a new customer" (2026-12-21): lifetime profit of one new customer by business type (online shop,
subscription, loans, credit cards, insurance; src/core/lifetime.py, config/business_types.json), i.e. the most
it is worth spending to win one. Saved as settings.json -> "lifetime_value"; shown, not yet used by the advice
(that needs new-customer counts from a CRM, Phase 2).
It is saved in clients/<client>/settings.json. Saving it refreshes the channel advice (the light part
of the trust check, a few seconds); the models themselves don't change, because the margin decides
what counts as "paying back", not what each channel earns.
"""

import json

import pandas as pd
import streamlit as st

from src.app import style
from src.core.errors import UserError
from src.core.paths import client_paths
from src.core.lifetime import business_types, defaults, saved, value
from src.core.profiles import break_even, choose_target, client_settings, profit_margin


def save_margin(client, margin):
    """Write the margin (a share, or None to remove it) to settings.json and refresh the channel advice."""
    path = client_paths(client)["root"] / "settings.json"
    settings = client_settings(client)
    if margin is None:
        settings.pop("profit_margin", None)
    else:
        settings["profit_margin"] = round(float(margin), 4)
    path.write_text(json.dumps(settings, indent=2))
    from src.measurement import trust                                  # light: no modelling libraries
    try:
        trust.run(client, what_if=False, say=lambda *_: None)
    except (UserError, FileNotFoundError):
        pass                                                            # no data or results yet: nothing to refresh


def save_lifetime(client, kind, inputs):
    """Write the calculator's business type and answers to settings.json (the advice doesn't change)."""
    path = client_paths(client)["root"] / "settings.json"
    settings = client_settings(client)
    settings["lifetime_value"] = {"type": kind, "inputs": {k: float(v) for k, v in inputs.items()}}
    path.write_text(json.dumps(settings, indent=2))


CURRENCIES = ["USD", "EUR", "GBP", "CAD", "AUD", "NZD", "CHF", "SEK", "NOK", "DKK", "JPY", "INR", "SGD", "HKD", "MXN",
              "BRL", "ZAR", "AED", "PLN"]


def save_currency(client, code):
    """Write the reporting currency to settings.json (USD, the default, is simply left out). The data is converted
    at the next refresh (data_ops/units.py), so the models re-run on the new amounts."""
    code = str(code).strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise UserError(f"'{code}' isn't a 3-letter currency code (e.g. USD, EUR, GBP).")
    path = client_paths(client)["root"] / "settings.json"
    settings = client_settings(client)
    if code == "USD":
        settings.pop("currency", None)
    else:
        settings["currency"] = code
    path.write_text(json.dumps(settings, indent=2))


def currency_card(client):
    """Reporting currency: every amount is converted into it with the client's daily exchange rates."""
    current = str(client_settings(client).get("currency") or "USD").upper()
    with style.card("currency", "Reporting currency", "Every amount is shown in this currency.",
                    help="Exports in another currency are converted at each day's rate, from an exchange-rate file "
                         "you add with your exports (columns Date, From, To, Rate; e.g. 2026-11-02, EUR, USD, 1.0841). "
                         "A missing rate is never guessed: TrueMix stops and lists the days to add."):
        options = CURRENCIES if current in CURRENCIES else [current, *CURRENCIES]
        code = st.selectbox("Currency", options, index=options.index(current), key=f"currency_{client}")
        st.caption("Exports without a currency column are taken to be in this currency already."
                   + (" Some screens still write amounts with a $ sign; they are in " + code + "." if code != "USD" else ""))
        if style.read_only():
            st.info("This is the online demo, so saving is switched off.", icon=":material/lock:")
        elif code != current and st.button("Save", key=f"currency_save_{client}", icon=":material/save:"):
            save_currency(client, code)
            st.success(f"Saved. The data is converted to {code} at the next 'Run everything' (the models then re-run).",
                       icon=":material/check_circle:")


def _dollars(x):
    return f"−${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def lifetime_card(client):
    """'Value of a new customer': lifetime profit by business type, the break-even cost to win one."""
    types = business_types()["types"]
    mine = saved(client_settings(client))
    with style.card("lifetime", "Value of a new customer",
                    "What one new customer is worth over their whole time with you, by type of business.",
                    help="For businesses whose customers pay over months or years (subscriptions, loans, cards, "
                         "insurance, shops with repeat buyers), break-even is about lifetime profit, not the first "
                         "sale. Profit in later years counts a little less (the discount rate), and the range shows "
                         "customers staying 25% shorter or longer, and losses or claims 25% higher or lower."):
        kind = st.selectbox("Type of business", list(types), key=f"lv_type_{client}",
                            index=list(types).index(mine["type"]) if mine else 0,
                            format_func=lambda k: types[k]["label"])
        start = mine["inputs"] if mine and mine["type"] == kind else defaults(kind)
        if kind.startswith("shop") and profit_margin(client) and not (mine and mine["type"] == kind):
            start = {**start, "margin": round(profit_margin(client) * 100)}      # the margin set above
        specs = types[kind]["inputs"]
        cols = st.columns(3)
        inputs = {}
        for i, spec in enumerate(specs):
            inputs[spec["key"]] = cols[i % 3].number_input(
                spec["label"], min_value=float(spec.get("min", 0)), max_value=float(spec.get("max", 1e9)),
                value=float(start[spec["key"]]), step=float(spec.get("step", 1)), help=spec.get("help"), format="%g",
                key=f"lv_{client}_{kind}_{spec['key']}")
        v = value(kind, inputs)
        who = v["customer"]
        if kind == "shop_once":
            st.markdown(f"**Profit per order: {_dollars(v['middle'])}.** So each $1 of ads must bring back at least "
                        f"${100 / inputs['margin']:.2f} in sales to pay for itself.")
        else:
            st.markdown(f"**Lifetime profit of one {who}: {_dollars(v['middle'])}** (cautious {_dollars(v['low'])}, "
                        f"hopeful {_dollars(v['high'])}).  \nSo you can spend up to about **{_dollars(v['middle'])}** "
                        f"in ads to win one {who}; above that it never pays for itself.")
            if v["low"] < 0:
                st.warning(f"In the cautious case a {who} loses money. The figures marked as uncertain (how long "
                           "customers stay, losses or claims) matter a lot here: worth checking them.",
                           icon=":material/warning:")
            if kind == "shop_repeat":
                first = inputs["order_value"] * inputs["margin"] / 100
                st.markdown(f"That is **{v['middle'] / first:.1f}×** the profit of the first order "
                            f"({_dollars(first)}): a channel that wins new customers is worth more than the sales "
                            "the models can see in their window.")
            rows = [{"Part": name, "Amount": _dollars(amount)} for name, amount in v["parts"]]
            span, unit = v["stay"]
            rows.append({"Part": f"Over {span:g} {unit}, in today's dollars ({inputs['discount']:g}% a year)",
                         "Amount": _dollars(v["middle"])})
            st.markdown(style.table(pd.DataFrame(rows), right=("Amount",)), unsafe_allow_html=True)
        st.caption(types[kind].get("used") or
                   f"TrueMix's models measure revenue or orders today, so the advice still uses the profit margin "
                   f"above. Judging each channel by its cost per {who} against this figure needs counts of each "
                   f"{who} from your CRM, and is planned.")
        if style.read_only():
            st.info("This is the online demo, so saving is switched off.", icon=":material/lock:")
        elif st.button("Save", key=f"lv_save_{client}", icon=":material/save:"):
            save_lifetime(client, kind, inputs)
            st.success("Saved.", icon=":material/check_circle:")


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Business settings", "Set once, usually by your analytics team.", client)

    with style.card("margin", "Profit margin", "What's left of each $1 of sales before ad spend.",
                    help="After product cost, shipping, payment fees and returns. It sets break-even: "
                         "with a 40% margin, each $1 of ads must bring back $2.50."):
        current = profit_margin(client)
        known = st.toggle("I know our profit margin", value=current is not None, key=f"margin_known_{client}")
        if known:
            pct = st.number_input("Profit margin (%)", min_value=1, max_value=100, step=1,
                                  value=int(round((current or 0.4) * 100)), key=f"margin_{client}")
            st.caption(f"With {pct}%, each $1 of ads must bring back at least ${100 / pct:.2f} in sales to pay for itself.")
        else:
            pct = None
            st.caption("Without it, TrueMix counts $1 back per $1 as break-even, which ignores product costs, "
                       "so it calls some channels profitable that aren't.")
        if style.read_only():
            st.info("This is the online demo, so saving is switched off. On your own copy of TrueMix, Save applies "
                    "the margin to the advice, the charts and the budget planner.", icon=":material/lock:")
        elif st.button("Save", type="primary", icon=":material/save:"):
            with st.spinner("Saving and refreshing the advice..."):
                save_margin(client, pct / 100 if pct else None)
            st.success("Saved. The advice, charts and budget planner now use it.", icon=":material/check_circle:")
        be = break_even(client, target)
        if be["value"] is not None:
            st.markdown(f"**Break-even now:** {be['text']}.")
        else:
            st.caption(f"Your target is {info['result_name']}s, not money, so the margin isn't used.")

    currency_card(client)
    lifetime_card(client)
