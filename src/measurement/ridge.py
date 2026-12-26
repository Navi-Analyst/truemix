"""
ridge.py: Model 2, a Robyn-style ridge regression MMM.

Uses the same building blocks as Meta's Robyn (which is an R tool), in Python:
  - Adstock (carry-over): geometric decay, 0.00 to 0.80
  - Saturation (diminishing returns): a Hill curve for each campaign
        effect = x^shape / (x^shape + half^shape)
    "half" is the spend level where the campaign reaches half its maximum
    effect, and "shape" controls how sharply returns start to fall.
  - Ridge regression: a regression that gently shrinks estimates to keep them stable
  - Many candidate models: we try thousands of random adstock/saturation
    settings and keep the best-fitting group (top 1%), not one "winner".
    Robyn does the same thing, because many settings fit about equally well.

The ROI is the median across the kept models, and the range is the 5th to 95th
percentile across them. A wide range honestly says "the data can't pin this down".

Difference from Robyn: Robyn also scores models on DECOMP.RSSD (how far each
campaign's share of results is from its share of spend). In our tests that
pulled ROIs towards spend shares and away from the truth, so it is off by default
(RSSD_WEIGHT = 0) but still calculated and saved for transparency.

Run from the project folder:  python -m src.measurement.ridge [client] [target]
"""

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line
from src.measurement.common import (lift_test_predictions, current_spend, decomposition_parts, decomposition_table, fit_summary, marginal_roi,
                                    per_day, predictions_table, save_model_outputs, show_results, target_from_command_line)
from src.measurement.prepare import adstock, build_inputs

MODEL = "ridge"
CANDIDATES = 6000          # random adstock/saturation settings to try
KEEP_SHARE = 0.01          # keep the best-fitting 1%
MIN_KEPT = 10              # ...but never fewer than this: a range across a handful of settings means nothing
RIDGE_LAMBDA = 1.0         # shrinkage strength (on standardized columns); results barely change with it
RSSD_WEIGHT = 0.0          # Robyn's spend-share penalty; 0 = selection by fit only
DECAY_RANGE = (0.0, 0.8)
HALF_RANGE = (0.3, 3.0)    # half-saturation point, as a multiple of the campaign's average adstocked spend
SHAPE_RANGE = (0.5, 3.0)
SEED = 7


def _hill(x, half, shape):
    return x ** shape / (x ** shape + half ** shape)


def _ridge(X, y, lam=RIDGE_LAMBDA):
    """Ridge regression on standardized columns; the intercept is not shrunk."""
    mu, sd = X[:, 1:].mean(0), X[:, 1:].std(0) + 1e-12
    Z = (X[:, 1:] - mu) / sd
    b = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - y.mean()))
    beta = b / sd
    return np.r_[y.mean() - mu @ beta, beta]


def fit(client, target=None):
    inputs = build_inputs(client, target)
    y = inputs["y"].to_numpy()
    spend = inputs["spend"]
    campaigns = list(spend.columns)
    n, h = len(y), inputs.get("holdout_periods", inputs["holdout_days"])
    train = np.arange(n) < n - h
    base = np.column_stack([np.ones(n), inputs["controls"].to_numpy()])
    first_media = base.shape[1]
    spend_share = (spend[train].sum() / spend[train].sum().sum()).to_numpy()

    rng = np.random.default_rng(SEED)
    decay_grid = np.round(np.arange(DECAY_RANGE[0], DECAY_RANGE[1] + 1e-9, 0.05), 2)
    stocked = {(c, d): adstock(spend[c].to_numpy(), d) for c in campaigns for d in decay_grid}

    def design(params):
        """The model's input table for one setting: base columns + one curved column per campaign."""
        media = []
        for c in campaigns:
            d, half, shape = params[c]
            s = stocked[(c, d)]
            media.append(_hill(s, half * s.mean(), shape))
        return np.column_stack([base] + media)

    # 1) Try many random settings; score each on the training days.
    #    Only the settings and scores are kept (not each table), so memory stays small.
    candidates = []
    for _ in range(CANDIDATES):
        params = {c: (float(rng.choice(decay_grid)), rng.uniform(*HALF_RANGE), rng.uniform(*SHAPE_RANGE))
                  for c in campaigns}
        X = design(params)

        b_train = _ridge(X[train], y[train])
        if (b_train[first_media:] < 0).any():        # ads can't reduce sales: discard
            continue
        resid = y[train] - X[train] @ b_train
        nrmse = np.sqrt(resid @ resid / train.sum()) / (y[train].max() - y[train].min())
        contrib = b_train[first_media:] * X[train, first_media:].sum(0)
        rssd = float(np.sqrt(((contrib / contrib.sum() - spend_share) ** 2).sum()))
        candidates.append({"params": params, "nrmse": nrmse, "rssd": rssd,
                           "score": nrmse + RSSD_WEIGHT * rssd})

    # 2) Keep the best group.
    if len(candidates) < MIN_KEPT:
        raise UserError(f"Model 2 can't give a reliable answer on this data: only {len(candidates)} of {CANDIDATES:,} settings "
                        f"gave every campaign a positive effect (it needs at least {MIN_KEPT}). The data can't separate the "
                        f"campaigns' effects from each other or from the rest of the business. Nothing was saved. "
                        f"A lift test on the largest campaigns would help.")
    candidates.sort(key=lambda m: m["score"])
    kept = candidates[:max(MIN_KEPT, int(len(candidates) * KEEP_SHARE))]
    for m in kept:                                   # rebuild the table for the kept few only
        m["X"] = design(m["params"])
        m["b_train"] = _ridge(m["X"][train], y[train])

    # 3) Holdout accuracy: the median prediction of the kept models on the hidden days.
    preds = np.array([m["X"] @ m["b_train"] for m in kept])      # every day, from the training fit
    daily_pred = np.median(preds, axis=0)
    pred = daily_pred[~train]
    holdout_mape = float(np.mean(np.abs(pred - y[~train]) / y[~train]))

    # 4) Refit each kept model on all days for ROIs, curves and R².
    level = current_spend(inputs)                    # today's daily spend, where marginal ROI is measured
    rois, mrois, contribs, fitted, curves_by_model = [], [], [], [], []
    parts_sum = None                                 # daily split, averaged over the kept models
    for m in kept:
        b = _ridge(m["X"], y)
        b_media = np.clip(b[first_media:], 0, None)
        parts = decomposition_parts(inputs, m["X"], b, first_media, b_media)
        parts_sum = parts if parts_sum is None else {k: parts_sum[k] + v for k, v in parts.items()}
        contrib = b_media * m["X"][:, first_media:].sum(0)
        contribs.append(contrib)
        rois.append(contrib / spend.sum().to_numpy())
        fitted.append(m["X"] @ b)
        model_curves, model_mrois = [], []
        for i, c in enumerate(campaigns):
            d, half, shape = m["params"][c]
            mean_stock = stocked[(c, d)].mean()
            # steady state: spending `s` every day builds up to s / (1 - decay)
            def curve(s, b=b_media[i], d=d, half=half, shape=shape, ms=mean_stock):
                return b * _hill(s / (1 - d), half * ms, shape)
            model_curves.append(curve(np.linspace(0, spend[c].max(), 21)))
            model_mrois.append(marginal_roi(curve, level[c]))
        curves_by_model.append(model_curves)
        mrois.append(model_mrois)

    rois, mrois, contribs = np.array(rois), np.array(mrois, dtype=float), np.array(contribs)
    fit_all = np.median(np.array(fitted), axis=0)
    r2 = float(1 - ((y - fit_all) ** 2).sum() / ((y - y.mean()) ** 2).sum())

    results, curves = [], []
    for i, c in enumerate(campaigns):
        decays = [m["params"][c][0] for m in kept]
        halves = [m["params"][c][1] for m in kept]
        shapes = [m["params"][c][2] for m in kept]
        results.append({
            "model": MODEL, "campaign": c, "platform": inputs["platform_of"].get(c, ""),
            "target": inputs["target"], "spend": round(spend[c].sum(), 2),
            "roi": float(np.median(rois[:, i])),
            "roi_low": float(np.percentile(rois[:, i], 5)),
            "roi_high": float(np.percentile(rois[:, i], 95)),
            "mroi": float(np.median(mrois[:, i])),
            "mroi_low": float(np.percentile(mrois[:, i], 5)),
            "mroi_high": float(np.percentile(mrois[:, i], 95)),
            "mroi_spend_level": round(float(per_day(level[c], inputs["grain"])), 2),
            "contribution": float(np.median(contribs[:, i])),
            "adstock_decay": float(np.median(decays)),
            "saturation": f"hill(half={np.median(halves):.2f}x avg, shape={np.median(shapes):.2f})",
            "range_type": f"90% range across the {len(kept)} best-fitting settings",
        })
        levels = np.linspace(0, spend[c].max(), 21)
        values = per_day(np.array([mc[i] for mc in curves_by_model]), inputs["grain"])
        for k, s in enumerate(levels):
            curves.append({"model": MODEL, "target": inputs["target"], "campaign": c,
                           "spend": round(per_day(s, inputs["grain"]), 2),
                           "contribution": float(np.median(values[:, k])),
                           "contribution_low": float(np.percentile(values[:, k], 5)),
                           "contribution_high": float(np.percentile(values[:, k], 95))})

    fit_row = fit_summary(MODEL, inputs, holdout_mape, r2, grain=inputs["grain"],
                          candidates_tried=CANDIDATES, candidates_valid=len(candidates), models_kept=len(kept),
                          median_rssd=float(np.median([m["rssd"] for m in kept])))
    results, curves = pd.DataFrame(results), pd.DataFrame(curves)
    decomposition = decomposition_table(MODEL, inputs, {k: v / len(kept) for k, v in parts_sum.items()})
    save_model_outputs(client, results, curves, fit_row, predictions_table(MODEL, inputs, daily_pred), decomposition)
    # What each holdout lift test should measure, once per kept setting (its 90% range across the settings).
    finals = [np.clip(_ridge(m["X"], y)[first_media:], 0, None) for m in kept]

    def effect(c, x):
        i = campaigns.index(c)
        out = []
        for m, b_media in zip(kept, finals):
            d, half, shape = m["params"][c]
            out.append(b_media[i] * _hill(adstock(x, d), half * stocked[(c, d)].mean(), shape))
        return np.array(out)
    lift_test_predictions(client, MODEL, inputs, effect)
    return inputs, results, fit_row


if __name__ == "__main__":
    client = client_from_command_line()
    print(f"\nFitting Model 2 (Robyn-style ridge) for {client}: trying {CANDIDATES:,} settings...")
    inputs, results, fit_row = fit(client, target_from_command_line())
    show_results(client, inputs, results, fit_row)
