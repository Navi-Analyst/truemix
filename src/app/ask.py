"""
ask.py: the "Ask TrueMix" page (2026-12-21; AI explanations, option A: rules and templates, no AI).

Type a question in your own words. TrueMix reads it with the marketing dictionary (config/glossary.json,
src/copilot/understand.py), says how it read it ("I read this as: ..."), and answers only from the saved results
(src/copilot/answers.py, every number checked against them). Up to two other readings are offered as buttons; when
the channel is unclear it asks which one. Topics it can't answer yet (forecasts, creatives, keywords...) are said so.
A question picker (narrows as you type) and the dictionary are there for people who prefer choosing to typing.
"""

import pandas as pd
import streamlit as st

from src.app import style
from src.copilot.answers import answer
from src.copilot.understand import fill, load_glossary, understand
from src.core.profiles import choose_target
from src.core.tables import load_table

BUSINESS = "_business"       # the "About" choice for business-wide questions
MAX_CHANNELS_AT_ONCE = 4  # a platform word answers for up to this many campaigns; more -> ask which
MAX_HISTORY = 40          # messages kept per client in this browser session


def _campaigns(client, target):
    """{campaign: platform} for the channels with advice, biggest spend first."""
    try:
        advice = load_table(client, "channel_advice")
    except FileNotFoundError:
        return {}
    advice = advice[advice["target"] == target].sort_values("spend_share", ascending=False)
    return dict(zip(advice["campaign"], advice["platform"]))


def _questions():
    return {q["id"]: q for q in load_glossary()["questions"]}


def _label(qid, campaign=None, term=None):
    return fill(_questions()[qid]["text"], campaign, term)


def reply(client, target, qid, campaign=None, term=None):
    """The answer to one question as markdown (never raises: a problem becomes a plain message)."""
    try:
        text, _ = answer(client, qid, campaign, target, term=term)
        return text
    except FileNotFoundError:
        return "There are no results for this yet: the models need to run first (Run everything on your PC)."
    except AssertionError:
        return "TrueMix couldn't answer this safely (a number didn't match the saved results), so it says nothing."


def respond(client, target, text, campaigns):
    """What TrueMix says to a typed question: {"text": markdown, "options": [{"label", "q", "campaign", "term"}]}."""
    r = understand(text, campaigns)
    examples = [{"label": _label(q, c), "q": q, "campaign": c, "term": None}
                for q, c in (("advice", next(iter(campaigns), None)), ("ranking", None), ("trust", None))]
    if not r["questions"]:
        lead = (f"{r['not_yet']} " if r["not_yet"] else "I couldn't match that to a question I can answer. ")
        return {"text": lead + "Here are some I can answer, or pick one from the list above.", "options": examples}

    top = r["questions"][0]
    note = f"*{r['not_yet']}* " if r["not_yet"] else ""
    heard = ", ".join(f"\"{w}\" = {label}" for w, label in r["heard"][:3])
    if top["level"] == "channel" and 1 < len(r["channels"]) <= MAX_CHANNELS_AT_ONCE:
        # A platform word ("facebook") covers several campaigns: answer each one rather than asking.
        names = [style.campaign_name(c) for c in r["channels"]]
        parts = [f"{note}I read this as: **{_label(top['id'], 'each one')}** ({', '.join(names[:-1])} and "
                 f"{names[-1]}: answered one by one below)"
                 + (f"  \n*({heard})*" if heard else "")]
        parts += [reply(client, target, top["id"], c, None) for c in r["channels"]]
        others = [{"label": "Or: " + _label(q["id"]), "q": q["id"], "campaign": None, "term": None}
                  for q in r["questions"][1:3] if q["level"] == "business"]
        return {"text": "\n\n---\n\n".join(parts), "options": others}
    if top["level"] == "channel" and len(r["channels"]) != 1:
        pool = r["channels"] or list(campaigns)
        ask = ("Which channel do you mean?" if r["channels"] else "Which channel?")
        return {"text": f"{note}I read this as: **{_label(top['id'])}** {ask}",
                "options": [{"label": style.campaign_name(c), "says": _label(top["id"], c), "q": top["id"],
                             "campaign": c, "term": None} for c in pool[:8]]}

    campaign = r["channels"][0] if top["level"] == "channel" else None
    term = r["term"] if top["level"] == "term" else None
    text = (f"{note}I read this as: **{_label(top['id'], campaign, term)}**"
            + (f"  \n*({heard})*" if heard else "") + "\n\n"
            + reply(client, target, top["id"], campaign, term))
    others = []
    for q in r["questions"][1:3]:
        c = campaign if q["level"] == "channel" else None
        if q["level"] == "channel" and not c:
            continue
        others.append({"label": "Or: " + _label(q["id"], c, r["term"]), "q": q["id"], "campaign": c,
                       "term": r["term"] if q["level"] == "term" else None})
    return {"text": text, "options": others}


def _history(client):
    return st.session_state.setdefault(f"ask_history_{client}", [])


def _add(client, role, text, options=None):
    history = _history(client)
    history.append({"role": role, "text": text, "options": options or []})
    del history[:-MAX_HISTORY]


def _ask_option(client, target, option):
    """A button was clicked: ask that exact question."""
    _add(client, "user", option.get("says") or option["label"].removeprefix("Or: "))
    _add(client, "assistant", reply(client, target, option["q"], option.get("campaign"), option.get("term")))


def _ask_picked(client, target, campaigns):
    qid = st.session_state.get("ask_pick")
    if not qid:
        return
    about = st.session_state.get("ask_pick_channel", BUSINESS)
    campaign = about if _questions()[qid]["level"] == "channel" and about != BUSINESS else None
    _ask_option(client, target, {"label": _label(qid, campaign), "q": qid, "campaign": campaign, "term": None})


def page():
    client = style.client_picker()
    style.header("Ask TrueMix", "Ask in your own words. Answers come only from your saved results; nothing is "
                                "made up.", client)
    target, _ = choose_target(client)
    campaigns = _campaigns(client, target)
    if not campaigns:
        st.info("There are no results for this client yet: the models need to run first.", icon=":material/info:")
        return

    typed = st.chat_input("e.g. how much more can I spend on brand search before it stops paying back?")
    if typed:
        _add(client, "user", typed)
        said = respond(client, target, typed, campaigns)
        _add(client, "assistant", said["text"], said["options"])

    with style.card("pick", help="Every question TrueMix can answer. First choose what it's about (your whole "
                                 "business or one channel); the list then shows the questions that fit. It narrows as "
                                 "you type in it."):
        c1, c2, c3 = st.columns([3, 5, 1], vertical_alignment="bottom")
        c1.selectbox("About", [BUSINESS] + list(campaigns), key="ask_pick_channel",
                     format_func=lambda c: "Your business as a whole" if c == BUSINESS else style.campaign_name(c))
        about = st.session_state.get("ask_pick_channel", BUSINESS)
        level = "business" if about == BUSINESS else "channel"
        fits = [q["id"] for q in load_glossary()["questions"] if q["level"] == level]
        if st.session_state.get("ask_pick") not in fits:            # the question was for the other choice
            st.session_state["ask_pick"] = None
        c2.selectbox("Or pick a question", fits, index=None, key="ask_pick",
                     placeholder="Pick a question (type to narrow the list)",
                     format_func=lambda qid: _label(qid, None if about == BUSINESS else about))
        c3.button("Ask", type="primary", disabled=not st.session_state.get("ask_pick"), on_click=_ask_picked,
                  args=(client, target, campaigns), key="ask_pick_go")

    history = _history(client)
    if not history:
        first = next(iter(campaigns))
        st.markdown("**Try one of these, or type your own below:**")
        examples = [("advice", first), ("break_even", first), ("extra_budget", None), ("trust", None),
                    ("platform_claim", list(campaigns)[min(1, len(campaigns) - 1)]), ("ranking", None)]
        cols = st.columns(2)
        for i, (q, c) in enumerate(examples):
            cols[i % 2].button(_label(q, c), key=f"ask_example_{i}", on_click=_ask_option, use_container_width=True,
                               args=(client, target, {"label": _label(q, c), "q": q, "campaign": c, "term": None}))
    for n, m in enumerate(history):
        with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/insights:"):
            st.markdown(m["text"])
            if n == len(history) - 1 and m["options"]:
                cols = st.columns(min(len(m["options"]), 4))
                for i, o in enumerate(m["options"]):
                    cols[i % len(cols)].button(o["label"], key=f"ask_opt_{n}_{i}", on_click=_ask_option,
                                               args=(client, target, o), use_container_width=True)
    if history:
        st.button("Start over", icon=":material/refresh:", key="ask_clear",
                  on_click=lambda: st.session_state.pop(f"ask_history_{client}", None))

    with st.expander("Marketing dictionary: the words TrueMix understands", icon=":material/menu_book:"):
        g = load_glossary()["concepts"]
        rows = [{"Term": c["label"], "Means": c["means"], "Also called": ", ".join(c["terms"][:8])}
                for k, c in g.items() if k not in ("definition", "why")]
        st.markdown(style.table(pd.DataFrame(rows)), unsafe_allow_html=True)
        st.caption("TrueMix reads questions with these words (no AI): it may misread an unusual phrasing, so it always "
                   "says how it read your question first.")


def channel_question_ids():
    """The per-channel questions, in the dictionary's order (used by Channel detail)."""
    return [q["id"] for q in load_glossary()["questions"] if q["level"] == "channel"]
