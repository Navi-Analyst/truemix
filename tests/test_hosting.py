"""Safety tests for hosting and for plugging in Model 3 (review #13).

1. The app, the charts and the comparison never load a heavy modelling library, so the free
   hosted app stays light (the app only reads saved results).
2. A dress rehearsal: a FAKE weekly Model 3 result (90% credible intervals, calibrated on LT-001)
   goes through the comparison, the lift-test check and the visual check page, so everything
   downstream is known to work before the real model exists.
"""

import subprocess
import sys

import pandas as pd
import pytest

HEAVY = ["pymc", "pytensor", "pymc_marketing", "tensorflow", "meridian", "jax", "numpyro"]


def test_app_and_charts_never_load_heavy_libraries():
    code = (
        "import sys\n"
        "import src.app.data_health, src.app.placeholders, src.app.style, src.app.what_to_do\n"
        "import src.measurement.trust, src.app.budget_planner, src.planning.optimizer, src.app.accuracy, src.app.channel, src.app.experiments, src.app.preparation, src.app.about\n"
        "import src.visuals.charts, src.visuals.report, src.measurement.compare\n"
        "import src.data_ops.pipeline\n"
        f"print(sorted(m for m in sys.modules if m.split('.')[0] in {HEAVY!r}))\n")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "[]", f"heavy libraries loaded: {run.stdout}"


def _to_weeks(table, value_cols, keys):
    """Sum daily rows to weeks dated by their Monday (what a weekly model will save)."""
    t = table.assign(date=table["date"].dt.to_period("W").dt.start_time)
    agg = {c: "sum" for c in value_cols}
    if "is_holdout" in t:
        agg["is_holdout"] = "max"
    return t.groupby(keys + ["date"], as_index=False).agg(agg)


def test_dress_rehearsal_for_a_weekly_model_3(demo_copy):
    from src.core.tables import load_table
    from src.measurement import regression
    from src.measurement.common import fit_summary, save_model_outputs
    from src.measurement.compare import compare, experiment_check
    from src.visuals.report import build

    inputs, results, fit = regression.fit(demo_copy, "revenue")
    m3 = "pymc_mmm"
    fake_results = results.assign(model=m3, range_type="90% credible interval")
    fake_curves = load_table(demo_copy, "response_curves").query("model == 'regression' and target == 'revenue'").assign(model=m3)
    preds = load_table(demo_copy, "model_predictions").query("model == 'regression' and target == 'revenue'")
    decomp = load_table(demo_copy, "model_decomposition").query("model == 'regression' and target == 'revenue'")
    fake_fit = fit_summary(m3, inputs, fit["holdout_mape"].item(), fit["r2"].item(),
                           calibrated_on="LT-001", grain="weekly")
    save_model_outputs(demo_copy, fake_results, fake_curves, fake_fit,
                       _to_weeks(preds, ["actual", "predicted"], ["model", "target"]).assign(model=m3),
                       _to_weeks(decomp, ["contribution"], ["model", "target", "component"]).assign(model=m3))
    from src.core.tables import save_rows                       # its own prediction of each holdout test
    save_rows(load_table(demo_copy, "model_lift_tests").query("model == 'regression'").assign(model=m3),
              demo_copy, "model_lift_tests")

    _, models, results_now, fit_now, comparison, stale = compare(demo_copy, "revenue")
    assert set(models) == {"regression", m3} and not stale
    # Fair accuracy: the weekly model (built from the daily one) scores the same on the same full weeks
    scores = fit_now.set_index("model")["holdout_weekly_mape"]
    assert scores[m3] == pytest.approx(scores["regression"]) and fit_now["holdout_weeks"].min() >= 12
    assert f"{m3}_mroi" in comparison.columns

    check = experiment_check(demo_copy, results_now, "revenue", fit_now).set_index("test")
    assert check.at["LT-001", f"{m3}_says"] == "used to calibrate (not independent)"
    # The weekly model's own prediction of the test reaches the check unchanged
    assert abs(check.at["LT-002", f"{m3}_roi"] - check.at["LT-002", "regression_roi"]) < 1e-6

    page = build(demo_copy, "revenue").read_text(encoding="utf-8")
    assert "Model 3: PyMC-Marketing" in page and "90% credible interval" in page
