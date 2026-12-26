"""
evidence.py: what each channel's lift test says next to the models, in one place for every page
(2026-12-17, marketing review #2: a real experiment must be visible wherever the models' range is shown).

  holdout_tests(client, target, models)  {campaign: summary of its latest holdout test vs each model}
  test_line(summary, names)              one plain sentence ("Your lift test (Mar 2026) measured $3.44 ...")

The models are never dropped or re-weighted (TrueMix doesn't pick a "best" model): the page only says which
models are above or below the test, and which one learned from it. Light (pandas only).
"""

import pandas as pd

from src.app import style
from src.app.what_to_do import _read
from src.core.tables import load_table


def _side(says):
    s = str(says)
    if s.startswith("used to calibrate"):
        return "learned"
    if s.startswith("consistent"):
        return "agrees"
    return "above" if "too high" in s else "below" if "too low" in s else "other"


def holdout_tests(client, target, models):
    """{campaign: {test, start, roi, low, high, sides: {model: agrees/above/below/learned}}} for the most
    recent holdout test on each channel (a holdout measures the return per $1, the figure shown in headlines)."""
    from src.measurement.compare import experiment_check            # pandas only
    try:
        load_table(client, "lift_tests")
    except FileNotFoundError:
        return {}
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)] if len(results) else results
    if results.empty:
        return {}
    fit = _read(client, "model_fit", target)
    check = experiment_check(client, results, target, fit=fit[fit["model"].isin(models)] if len(fit) else None)
    if check is None or check.empty:
        return {}
    tests = load_table(client, "lift_tests").set_index("test_id")
    out = {}
    for _, c in check[check["type"] == "holdout"].iterrows():
        lo, hi = (float(x) for x in c["test_range"].split("-"))
        start = pd.Timestamp(tests.loc[c["test"], "start_date"])
        if c["campaign"] in out and out[c["campaign"]]["start"] > start:
            continue                                                   # keep the most recent test
        out[c["campaign"]] = {"test": c["test"], "start": start, "roi": float(c["test_roi"]), "low": lo, "high": hi,
                              "sides": {m: _side(c[f"{m}_says"]) for m in models
                                        if f"{m}_says" in c and pd.notna(c[f"{m}_says"])}}
    return out


def test_line(t, money=True):
    """'Your lift test (Mar 2026) measured $3.44 per $1. 2 of 3 models are below it (...); PyMC-Marketing learned from it.'"""
    fmt = (lambda v: f"${v:.2f}") if money else (lambda v: f"{v:.3f}")
    sides = t["sides"]
    judged = [m for m, s in sides.items() if s != "learned"]
    parts = []
    for side, words in (("below", "below it"), ("above", "above it"), ("agrees", "in line with it")):
        named = [m for m in judged if sides[m] == side]
        if named:
            parts.append(f"{len(named)} of {len(sides)} models {'is' if len(named) == 1 else 'are'} {words} "
                         f"({', '.join(style.model_name(m) for m in named)})")
    learned = [style.model_name(m) for m, s in sides.items() if s == "learned"]
    text = f"Your lift test ({t['start']:%b %Y}) measured {fmt(t['roi'])} per $1 ({fmt(t['low'])}–{fmt(t['high'])})."
    if parts:
        text += " " + "; ".join(parts) + "."
    if learned:
        names = " and ".join(learned) if len(learned) <= 2 else ", ".join(learned[:-1]) + " and " + learned[-1]
        text += f" {names} learned from it, so it isn't an independent check of {'that model' if len(learned) == 1 else 'those models'}."
    return text
