"""
understand.py: turn a typed question into "which question, about which channel" (AI Copilot module, option A: rules,
no AI; 2026-12-20). The words come from config/glossary.json (the marketing dictionary), not from code.

How it reads a question:
  1. Lower case, punctuation removed.
  2. Marketing terms are found longest first ("marginal roas" before "roas"), each phrase used once.
  3. Channels are found the same way: platform nicknames (FB -> every Meta campaign) and words in campaign names
     (branded -> brand, remarketing -> retargeting), then the campaign(s) matching the most words.
  4. Each question scores the weights of the ideas found (each idea counted once); the best ones are suggested.
  5. Topics TrueMix can't answer yet (forecasts, creatives, keywords...) are recognised and said so.
It never answers by itself: the app shows what it understood ("Did you mean ...?") before answering.

Try it:  python -m src.copilot.understand "how much more can I spend on brand search before it stops paying?"
"""

import json
import re
import sys
from functools import lru_cache

from src.core.paths import PROJECT_ROOT

GLOSSARY = PROJECT_ROOT / "config" / "glossary.json"
# Concepts whose phrases contain a channel word that isn't a channel there ("cost per acquisition", "brand lift").
NOT_CHANNEL_WORDS = ("cost_per", "lift_test", "baseline")


@lru_cache(maxsize=1)
def load_glossary():
    return json.loads(GLOSSARY.read_text(encoding="utf-8"))


def normalize(text):
    text = str(text).lower().replace("'", "").replace("’", "")
    text = re.sub(r"\$", " $ ", text)
    return " ".join(re.sub(r"[^a-z0-9$]+", " ", text).split())


def _find(text, phrases):
    """Non-overlapping phrases found in the text, longest first: [(phrase, key)]. phrases = {phrase: key}."""
    words, used, found = normalize(text).split(), set(), []
    for phrase in sorted(phrases, key=lambda p: -len(normalize(p).split())):
        target = normalize(phrase).split()
        n = len(target)
        if not n:
            continue
        for i in range(len(words) - n + 1):
            span = set(range(i, i + n))
            if words[i:i + n] == target and not span & used:
                used |= span
                found.append((phrase, phrases[phrase]))
    return found


def _concept_phrases(g, keys=None):
    return {t: k for k, c in g["concepts"].items() if keys is None or k in keys for t in c["terms"]}


def name_words(campaign):
    """Search_NonBrand -> {'search', 'nonbrand'}; YouTube_Awareness -> {'youtube', 'awareness'}."""
    return {w for w in re.split(r"[_\s\-]+", str(campaign).lower()) if w}


def find_channels(text, campaigns):
    """The campaigns a question is about. campaigns = {name: platform}. Returns (campaign list, phrases used)."""
    g = load_glossary()
    # Remove phrases where a channel word means something else ("cost per acquisition", "search terms").
    masked = normalize(text)
    blockers = {**_concept_phrases(g, NOT_CHANNEL_WORDS),
                **{t: k for k, topic in g["not_yet"]["topics"].items() for t in topic["terms"]}}
    for phrase, _ in _find(masked, blockers):
        masked = re.sub(rf"\b{re.escape(normalize(phrase))}\b", " ", masked)

    aliases = {a: ("platform", p) for p, names in g["channels"]["platform"].items() for a in names}
    aliases.update({a: ("word", w) for w, names in g["channels"]["word"].items() for a in names})
    for c in campaigns:                                   # every word of every campaign name is its own alias
        for w in name_words(c):
            aliases.setdefault(w, ("word", w))
    found = _find(masked, aliases)
    platforms = {v for _, (kind, v) in found if kind == "platform"}
    words = {v for _, (kind, v) in found if kind == "word"}

    pool = [c for c, p in campaigns.items() if not platforms or p in platforms]
    if words:
        scores = {c: len(words & name_words(c)) for c in pool}
        best = max(scores.values(), default=0)
        chosen = [c for c in pool if best and scores[c] == best]
    else:
        chosen = pool if platforms else []
    return chosen, [p for p, _ in found]


def understand(text, campaigns=None):
    """What a typed question asks. campaigns = {campaign: platform} for the client (may be empty).
    Returns {"questions": [{"id", "text", "score", "level"}] best first (at most 3),
             "channels": [campaign...], "concepts": [...], "heard": [(phrase, label)], "not_yet": reason or None,
             "term": the concept a definition question asks about (or None)}."""
    g, campaigns = load_glossary(), campaigns or {}
    found = _find(text, _concept_phrases(g))
    concepts = list(dict.fromkeys(k for _, k in found))
    channels, channel_words = find_channels(text, campaigns)
    topics = _find(text, {t: k for k, topic in g["not_yet"]["topics"].items() for t in topic["terms"]})
    not_yet = g["not_yet"]["topics"][topics[0][1]]["reason"] if topics else None

    # A definition question ("what is adstock?") asks about the term, not about a channel.
    subject = [c for c in concepts if c not in ("definition", "why", "advice")]
    term = subject[0] if "definition" in concepts and subject and not channels else None

    scored = []
    for q in g["questions"]:
        score = sum(w for c, w in q["concepts"].items() if c in concepts)
        if q["id"] == "define":
            score = score + 1 if term else 0                 # "what is adstock?" asks for the meaning first
        if not score:
            continue
        if q["level"] == "channel" and channels:
            score += 0.5
        if q["level"] == "business" and not channels:
            score += 0.5
        scored.append({"id": q["id"], "text": q["text"], "score": score, "level": q["level"]})
    scored.sort(key=lambda q: -q["score"])           # stable: ties keep the dictionary's order
    if not_yet:                                       # a topic we can't answer: keep only strong matches
        scored = [q for q in scored if q["score"] >= 3]
    if not scored and channels:                       # just a channel name: the usual channel questions
        scored = [{"id": q["id"], "text": q["text"], "score": 0, "level": q["level"]}
                  for q in g["questions"] if q["id"] in ("advice", "why", "return")]

    labels = {k: c["label"] for k, c in g["concepts"].items()}
    heard = [(p, labels[k]) for p, k in found if k not in ("definition", "why")]
    return {"questions": scored[:3], "channels": channels, "concepts": concepts, "heard": heard,
            "channel_words": channel_words, "not_yet": not_yet, "term": term}


def fill(question_text, channel=None, term=None):
    """The question as shown to the user, with its channel or term filled in."""
    g = load_glossary()
    label = g["concepts"][term]["label"] if term else ""
    return question_text.replace("{channel}", str(channel or "a channel").replace("_", " ")).replace("{term}", label)


if __name__ == "__main__":
    from src.core.tables import load_table
    from src.core.paths import CLIENTS_DIR
    client = "demo_ecommerce" if (CLIENTS_DIR / "demo_ecommerce").exists() else None
    ads = load_table(client, "ads_daily") if client else None
    names = dict(ads.groupby("campaign")["platform"].first()) if ads is not None else {}
    asked = " ".join(sys.argv[1:]) or "what's the roi on brand search?"
    r = understand(asked, names)
    print(f"Question: {asked}")
    print(f"Heard   : {r['heard']}  channel words: {r['channel_words']}")
    print(f"Channels: {r['channels']}")
    if r["not_yet"]:
        print(f"Not yet : {r['not_yet']}")
    for q in r["questions"]:
        print(f"  {q['score']:>4}  {fill(q['text'], (r['channels'] or [None])[0], r['term'])}")
