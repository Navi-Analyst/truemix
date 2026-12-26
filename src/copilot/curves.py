"""
curves.py: what the saved response curves say about a channel's limits (AI Copilot module, 2026-12-20).

From each model's response curve (revenue per day at each daily spend level, table response_curves):
  - the next $1 at every spend level (the curve's steepness between two saved points);
  - the BREAK-EVEN point: the spend level after which the next $1 stays below the break-even;
  - the SATURATION point: the spend level after which the next $1 stays below a tenth of the best it ever does.
A model whose curve is a straight line (the Simple baseline) has neither point and is reported as such.
Points beyond the curve's end are reported as "beyond" with the end level; the curves reach about twice the
highest spend the channel has had, and beyond that highest spend they are the models' guesses.
"""

import numpy as np
import pandas as pd

SATURATION_SHARE = 0.10    # "stops doing much": the next $1 brings back under a tenth of its best
STRAIGHT = 0.05            # a curve whose steepness varies by under 5% is a straight line


def steepness(curve):
    """(midpoints, next $1 at each) from one model's curve: a DataFrame with spend and contribution per day."""
    c = curve.sort_values("spend").drop_duplicates("spend")
    s, y = c["spend"].to_numpy(float), c["contribution"].to_numpy(float)
    return (s[:-1] + s[1:]) / 2, np.diff(y) / np.diff(s)


def _crossing(mid, d, level):
    """The spend after which the next $1 stays below level: a number, "never" (always below) or "beyond"."""
    above = np.flatnonzero(d >= level)
    if not len(above):
        return "never"
    k = above[-1]
    if k == len(d) - 1:
        return "beyond"
    return float(mid[k] + (d[k] - level) / (d[k] - d[k + 1]) * (mid[k + 1] - mid[k]))


def limits(curve, today, break_even=None):
    """Per model: {"straight", "break_even", "saturation", "curve_end", "next_today", "best", "share_of_best"}."""
    mid, d = steepness(curve)
    out = {"curve_end": float(curve["spend"].max()), "next_today": float(np.interp(today, mid, d)),
           "best": float(d.max())}
    out["straight"] = bool(d.max() - d.min() <= STRAIGHT * max(abs(d.max()), 1e-12))
    out["share_of_best"] = out["next_today"] / out["best"] if out["best"] > 0 else None
    out["break_even"] = None if out["straight"] or break_even is None else _crossing(mid, d, break_even)
    out["saturation"] = None if out["straight"] or out["best"] <= 0 else _crossing(mid, d, SATURATION_SHARE * out["best"])
    return out
