"""
accuracy.py: the dashboard's "Model accuracy" page (2026-12-17).

The question it answers: "why should I trust these models?", and, as honestly, what accuracy does NOT prove.
  - each model's error on the weeks it never saw (the same full weeks for every model, compare.weekly_holdout),
    next to a simple guess that repeats the average of the 13 weeks before (compare.simple_guess_holdout)
  - actual vs predicted, week by week, with the hidden weeks shaded
  - the limit of fit: models that predict equally well can still disagree a lot about a channel's return
  - each model's checks (lift test used, sampler checks for the Bayesian model, data period)
  - on the sample data only: how close each model gets to the known answer

Reads saved tables only (model_fit, model_predictions, model_results). Light.
"""

import pandas as pd
import streamlit as st

from src.app import style
from src.app.overview import _current_models
from src.app.what_to_do import _read
from src.core.profiles import choose_target
from src.measurement.compare import simple_guess_holdout, truth_scores, weekly_holdout
from src.visuals import charts


def _checks(row):
    """Plain words for the sampler checks of a Bayesian model (results are only saved when they pass)."""
    if pd.isna(row.get("rhat_max")):
        return "Not needed"
    return f"Passed ({int(row['divergences'])} divergences, R-hat {row['rhat_max']:.3f})"


def _widest_disagreement(results):
    """The channel where the models' average returns are furthest apart: (campaign, low, high)."""
    spread = results.groupby("campaign")["roi"].agg(["min", "max"])
    spread = spread[spread["min"] > 0]
    if spread.empty:
        return None
    c = (spread["max"] / spread["min"]).idxmax()
    return c, spread.at[c, "min"], spread.at[c, "max"]


def page():
    client = style.client_picker()
    target, info = choose_target(client)
    style.header("Model accuracy", "How well each model predicts weeks it never saw, and what that does and doesn't prove.",
                 client)
    models = _current_models(client, target)
    if not models:
        st.info("No up-to-date model results yet. Run the refresh (python -m src.refresh), or ask your analytics team.",
                icon=":material/hourglass_empty:")
        return
    scores = weekly_holdout(client, target, models).set_index("model")
    guess = simple_guess_holdout(client, target, models)
    weeks = int(scores["holdout_weeks"].max())

    # --- Headline: error on the hidden weeks ------------------------------------------
    cols = st.columns(len(models) + 1)
    for col, m in zip(cols, models):
        err = scores.at[m, "holdout_weekly_mape"] if m in scores.index else float("nan")
        col.metric(style.model_name(m), "–" if pd.isna(err) else f"{err:.1%} off",
                   help=f"Average miss on {weeks} weeks this model never saw while learning "
                        f"(the same weeks for every model).")
    if guess:
        cols[-1].metric("Simple guess", f"{guess['error']:.1%} off",
                        help="A forecast that just repeats the average of the 13 weeks before. "
                             "A model that can't beat it hasn't learned much.")
    best = scores["holdout_weekly_mape"].min()
    if guess and pd.notna(best):
        if scores["holdout_weekly_mape"].max() < guess["error"]:
            st.markdown(f"Every model predicts the {weeks} hidden weeks better than a simple guess "
                        f"({best:.1%}–{scores['holdout_weekly_mape'].max():.1%} off, against {guess['error']:.1%}).")
        else:
            st.warning("At least one model does no better than a simple guess on the hidden weeks: treat its "
                       "answers as rough.", icon=":material/warning:")

    # --- Actual vs predicted ---------------------------------------------------------
    predictions = _read(client, "model_predictions", target)
    predictions = predictions[predictions["model"].isin(models)]
    with style.card("fit", f"Weekly {info['result_name']}: actual vs each model",
                    help="The black line is what really happened. The shaded weeks at the end were hidden from "
                         "the models while they learned, so they are a fair test."):
        fig = charts.fit_chart(predictions, info["result_name"], names=style.MODEL_NAMES)
        fig.for_each_trace(lambda t: t.update(name="Actual") if t.name == "actual" else None)
        fig.update_yaxes(title=None, tickprefix="$" if info["is_money"] else "", tickformat="~s")
        st.plotly_chart(style.style_figure(fig, height=380), width="stretch", theme=None)

    # --- What accuracy doesn't prove -------------------------------------------------
    results = _read(client, "model_results", target)
    results = results[results["model"].isin(models)]
    widest = _widest_disagreement(results)
    with style.card("limits", "Good predictions don't prove the returns are right"):
        if widest:
            c, lo, hi = widest
            st.markdown(f"All {len(models)} models predict the hidden weeks about equally well, yet they put "
                        f"**{style.campaign_name(c)}**'s return between **${lo:.2f} and ${hi:.2f}** per $1. "
                        "Many different splits of the same sales fit the past equally well. That's why TrueMix "
                        "never picks a \"best\" model, checks the models against lift tests, and only suggests "
                        "moving money where every model agrees.")

    # --- Each model's checks ---------------------------------------------------------
    fit = _read(client, "model_fit", target).set_index("model")
    rows = []
    for m in models:
        f = fit.loc[m]
        err = scores.at[m, "holdout_weekly_mape"] if m in scores.index else float("nan")
        rows.append({"Model": style.model_name(m),
                     "Hidden weeks: off by": "–" if pd.isna(err) else f"{err:.1%}",
                     "Learned from a lift test": f["calibrated_on"] if isinstance(f["calibrated_on"], str) and f["calibrated_on"] else "No",
                     "Works on": "weekly totals" if f["grain"] == "weekly" else "daily data",
                     "Sampler checks": _checks(f),
                     "Data up to": f"{pd.Timestamp(f['train_end']):%d %b %Y}"})
    with style.card("checks", "Each model's checks",
                    help="Sampler checks apply to the Bayesian model only: its results are refused unless every "
                         "check passes (no divergences, R-hat at most 1.01, enough effective samples)."):
        st.markdown(style.table(pd.DataFrame(rows), right=("Hidden weeks: off by",)), unsafe_allow_html=True)

    # --- Sample data only: against the answer key ----------------------------------------
    truth = truth_scores(client, results) if info["is_money"] else None
    if truth is not None:
        with st.expander("Against the answer key (sample data only)", icon=":material/fact_check:"):
            st.caption("The sample data was generated with known true returns, so here we can check the models directly. "
                       "Real businesses have no answer key: that's what lift tests are for.")
            priors = {"(prior only)": ", before seeing any data",
                      "(prior incl. lift test)": ", before seeing any data (lift test only)",
                      "(default prior)": ", before seeing any data or the lift test"}
            keep = [k for m in models for k in (m, *(f"{m} {p}" for p in priors),
                                                 f"{m}_uncalibrated (default prior)") if k in truth.index]
            t = truth.loc[list(dict.fromkeys(keep))]

            def label(k):
                for p, words in priors.items():
                    if k.endswith(p):
                        base = k.replace(f" {p}", "")
                        return style.model_name(base.replace("_uncalibrated", "") if p == "(default prior)" else base) + words
                return style.model_name(k)
            table = pd.DataFrame({
                "Model": [label(k) for k in t.index],
                "Return per $1: average miss": [f"${v:.2f}" for v in t["avg_error"]],
                "Truth inside its range": t["avg_inside"].tolist(),
                "Next $1: average miss": [f"${v:.2f}" for v in t["next_$_error"]],
                "Puts channels in the right order": [f"{round(v, 2) + 0:+.2f}" for v in t["next_$_rank_match"]],
            })
            st.markdown(style.table(table, right=("Return per $1: average miss", "Next $1: average miss",
                                                  "Puts channels in the right order")), unsafe_allow_html=True)
            if any(k.endswith(tuple(priors)) for k in t.index):
                st.caption("\"Before seeing any data\" is the model's starting assumptions alone. Wide assumptions "
                           "catch the truth inside their range too, so the real sign of learning is the smaller miss.")
            st.caption("\"Right order\" is a rank correlation for the next $1: +1 = perfect, 0 = no better than "
                       "chance. No model ranks the channels well yet, which is why the budget planner moves at most 10%.")
