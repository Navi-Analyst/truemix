"""
stats.py: statistical conventions shared by every model, the comparison and the charts.

All ranges in TrueMix are 90% ranges, so models can be compared like with like:
a 95% range is about 19% wider than a 90% range for the same estimate, which would make
one model look less precise and change the "agree", "weak evidence" and "pays back" labels.
"""

RANGE_LEVEL = 0.90      # every range covers 90%: e.g. the 5th to 95th percentile
Z90 = 1.645             # for normal-based ranges: estimate +/- 1.645 standard errors covers 90%
