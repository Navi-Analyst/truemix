"""
regression.py: Model 1, the simple regression baseline.

  target = baseline (trend + weekends + seasonality + holidays)
           + sum over campaigns of  beta x adstocked spend

- Adstock (carry-over) is included: for each campaign we try decay values
  0.00 to 0.80 and keep the one that fits best.
- Diminishing returns are deliberately NOT included. Every extra dollar is
  assumed to work as well as the first. That keeps it simple, and it's why
  this baseline tends to UNDERESTIMATE ROI when returns really do diminish.
  Model 2 (Robyn-style ridge) adds that curve.

Accuracy test: settings are chosen and fitted on all but the last 90 days, then
used to predict those 90 hidden days. Final ROIs come from a fit on all days.

Output (via save_rows, so other models' rows are kept):
  results/model_results.csv, results/response_curves.csv, results/model_fit.csv

Run from the project folder:  python -m src.measurement.regression [client] [target]
"""

import numpy as np
import pandas as pd

from src.core.paths import client_from_command_line
from src.measurement.common import (current_spend, decomposition_parts, decomposition_table, fit_summary, per_day,
                                     lift_test_predictions,
                                    predictions_table, save_model_outputs, show_results, target_from_command_line)
from src.core.stats import Z90
from src.measurement.prepare import adstock, build_inputs

MODEL = "regression"
DECAY_GRID = np.round(np.arange(0, 0.85, 0.05), 2)
SEARCH_PASSES = 3


def _design(inputs, decays, cache):
    """The table of explanatory columns: intercept, controls, then one adstocked column per campaign."""
    media = []
    for c in inputs["spend"].columns:
        key = (c, decays[c])
        if key not in cache:
            cache[key] = adstock(inputs["spend"][c].to_numpy(), decays[c])
        media.append(cache[key])
    n = len(inputs["dates"])
    return np.column_stack([np.ones(n), inputs["controls"].to_numpy()] + media)


def _ols(X, y):
    """Ordinary least squares: coefficients and their standard errors."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    sigma2 = resid @ resid / (len(y) - X.shape[1])
    se = np.sqrt(np.diag(sigma2 * np.linalg.pinv(X.T @ X)))
    return beta, se


def _search_decays(inputs, rows, cache):
    """Try each decay for one campaign at a time, keeping the best; repeat a few passes."""
    y = inputs["y"].to_numpy()[rows]
    decays = {c: 0.3 for c in inputs["spend"].columns}

    def error(d):
        X = _design(inputs, d, cache)[rows]
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        return float(((y - X @ beta) ** 2).sum())

    for _ in range(SEARCH_PASSES):
        for c in decays:
            decays[c] = min(DECAY_GRID, key=lambda g: error({**decays, c: float(g)}))
    return {c: float(v) for c, v in decays.items()}


def fit(client, target=None):
    inputs = build_inputs(client, target)
    y = inputs["y"].to_numpy()
    n, h = len(y), inputs.get("holdout_periods", inputs["holdout_days"])
    train = np.arange(n) < n - h
    cache = {}
    campaigns = list(inputs["spend"].columns)
    first_media = 1 + inputs["controls"].shape[1]

    # 1) Pick decays and fit on the training days; predict the hidden last 90 days.
    decays = _search_decays(inputs, train, cache)
    X = _design(inputs, decays, cache)
    beta_train, _ = _ols(X[train], y[train])
    pred = X[~train] @ beta_train
    holdout_mape = float(np.mean(np.abs(pred - y[~train]) / y[~train]))

    # 2) Final fit on all days for the ROIs.
    beta, se = _ols(X, y)
    fitted = X @ beta
    r2 = float(1 - ((y - fitted) ** 2).sum() / ((y - y.mean()) ** 2).sum())

    level = current_spend(inputs)
    results, curves = [], []
    for i, c in enumerate(campaigns):
        j = first_media + i
        total_spend = inputs["spend"][c].sum()
        per_dollar = X[:, j].sum() / total_spend          # adstocked units per $ spent
        roi = beta[j] * per_dollar
        half_width = Z90 * se[j] * per_dollar          # 90% range, like every model
        results.append({"model": MODEL, "campaign": c, "platform": inputs["platform_of"].get(c, ""),
                        "target": inputs["target"], "spend": round(total_spend, 2),
                        "roi": roi, "roi_low": roi - half_width, "roi_high": roi + half_width,
                        # No diminishing returns in this model, so the next dollar works like
                        # every other: marginal ROI = steady-state return per $ = beta / (1 - decay).
                        # No recent spend: no "next dollar" to judge (like every other model, via
                        # common.marginal_roi); found on a real brand whose Shopping campaign had stopped.
                        "mroi": beta[j] / (1 - decays[c]) if level[c] > 0 else np.nan,
                        "mroi_low": (beta[j] - Z90 * se[j]) / (1 - decays[c]) if level[c] > 0 else np.nan,
                        "mroi_high": (beta[j] + Z90 * se[j]) / (1 - decays[c]) if level[c] > 0 else np.nan,
                        "mroi_spend_level": round(float(per_day(level[c], inputs["grain"])), 2),
                        "contribution": beta[j] * X[:, j].sum(),
                        "adstock_decay": decays[c], "saturation": "none",
                        "range_type": "90% confidence interval"})

        # Response curve: steady daily result if this campaign spent `s` every day.
        max_spend = inputs["spend"][c].max()
        for s in np.linspace(0, max_spend, 21):
            curves.append({"model": MODEL, "target": inputs["target"], "campaign": c,
                           "spend": round(per_day(s, inputs["grain"]), 2),
                           "contribution": per_day(beta[j] * s / (1 - decays[c]), inputs["grain"])})

    fit_row = fit_summary(MODEL, inputs, holdout_mape, r2, grain=inputs["grain"])
    results, curves = pd.DataFrame(results), pd.DataFrame(curves)
    decomposition = decomposition_table(MODEL, inputs, decomposition_parts(inputs, X, beta, first_media))
    save_model_outputs(client, results, curves, fit_row, predictions_table(MODEL, inputs, X @ beta_train),
                       decomposition)
    # What each holdout lift test should measure. A straight line in adstocked spend, so the 90% range
    # scales with the coefficient's own range.
    col = {c: first_media + i for i, c in enumerate(campaigns)}
    scale = {c: ((beta[j] - Z90 * se[j]) / beta[j], (beta[j] + Z90 * se[j]) / beta[j]) if beta[j] else (1.0, 1.0)
             for c, j in col.items()}
    lift_test_predictions(client, MODEL, inputs, lambda c, x: beta[col[c]] * adstock(x, decays[c]), scale=scale)
    return inputs, results, fit_row


if __name__ == "__main__":
    client = client_from_command_line()
    print(f"\nFitting Model 1 (regression baseline) for {client}...")
    inputs, results, fit_row = fit(client, target_from_command_line())
    show_results(client, inputs, results, fit_row)
