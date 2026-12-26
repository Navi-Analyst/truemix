"""
models.py: which model runs count, shared by every module (2026-12-20; moved from measurement/trust.py).

A model run "without the lift test" is a CHECK run when its calibrated version is current: it shows what the
lift test changed, but it doesn't vote in the advice, warnings or explanations. On data without lift tests
(no calibrated run) the uncalibrated run counts as a normal model.
"""

CHECK_RUNS = {"pymc_mmm": ("pymc_mmm_uncalibrated", "pymc_mmm_uncalibrated_long"),
              "meridian_mmm": ("meridian_mmm_uncalibrated",)}


def check_runs_among(present):
    """The check-only runs among the models present (a set of model names)."""
    present = set(present)
    return tuple(twin for main, twins in CHECK_RUNS.items() if main in present for twin in twins)


def counted(present):
    """The models that count, from the models present, in the order given."""
    skip = set(check_runs_among(present))
    return [m for m in present if m not in skip]
