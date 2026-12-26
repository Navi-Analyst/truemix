"""
compare.py: compare every model that has been run, side by side.

Reads ONLY the saved results tables (model_results, model_fit), so new models
show up here automatically once they've been run. Models run on older data are
left out (see data_version), with a note saying which to re-run.

The labels use MARGINAL ROI (the return on the next 10% of spend at today's
level), because that is what a budget decision changes. Average ROI is shown in
each model's own output.

For each campaign it answers:
  agreement  paused         : no spend in the last ~90 days, so no next-dollar ROI
             agree          : ranges overlap AND the estimates are within 1.5x of each other
             partly         : ranges overlap, but the estimates are far apart
             disagree       : at least two models' ranges don't overlap at all
             only one model : nothing to compare yet
  evidence   weak           : some model's range is wider than its estimate (roughly +/-50%)
                              or reaches zero, so "agree" means little: wide ranges always overlap
             ok             : otherwise
  pays_back  (revenue target only) does the NEXT dollar earn back more than a dollar?
             yes       : every model's whole range is above 1
             no        : every model's whole range is below 1
             uncertain : otherwise

It deliberately does NOT pick a "best model". Good fit doesn't mean correct ROIs.

Demo clients with an answer key also get a "vs truth" score per model.

Output: results/model_comparison.csv (one block of rows per target; numbers, not text)
Run from the project folder:  python -m src.measurement.compare [client] [target]
"""

import numpy as np
import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line
from src.core.profiles import break_even, choose_target
from src.core.stats import Z90
from src.core.tables import data_version, load_table, save_rows
from src.measurement.common import answer_key, cost_per_result, target_from_command_line

AGREE_RATIO = 1.5      # the largest estimate may be at most 1.5x the smallest to count as "agree"
WEAK_WIDTH = 1.0       # a range wider than 1.0x its estimate (about +/-50%) is weak evidence
BREAKEVEN = 1.0        # revenue ROI above this pays back when no profit margin is set (see profiles.break_even)


def _labels(est, lo, hi, is_revenue, breakeven=BREAKEVEN):
    """agreement, evidence and pays_back for one campaign, from each model's estimate and range."""
    known = est.notna() & lo.notna() & hi.notna()
    if not known.any():                        # no recent spend: there is no "next dollar" to judge
        return "paused", "n/a", "n/a" if is_revenue else ""
    est, lo, hi = est[known], lo[known], hi[known]
    if len(est) == 1:
        agreement = "only one model"
    else:
        overlap = lo.max() <= hi.min()
        ratio = est.max() / est.min() if est.min() > 0 else np.inf
        agreement = "disagree" if not overlap else ("agree" if ratio <= AGREE_RATIO else "partly")
    weak = ((hi - lo) > WEAK_WIDTH * est.abs()) | (lo <= 0)
    evidence = "weak" if weak.any() else "ok"
    pays_back = ""
    if is_revenue:
        pays_back = ("yes" if (lo > breakeven).all() else "no" if (hi < breakeven).all() else "uncertain")
    return agreement, evidence, pays_back


def compare(client, target=None, skip=(), save=True):
    """skip: models to leave out (e.g. benchmark runs that failed Model 3's convergence rules).
    save=False: don't overwrite the saved model_comparison table (used by the trust check, which leaves out
    the check-only runs but must not change what `compare` itself saved)."""
    target, _ = choose_target(client, target)
    results = load_table(client, "model_results")
    results = results[(results["target"] == target) & ~results["model"].isin(skip)]
    fit = load_table(client, "model_fit")
    fit = fit[(fit["target"] == target) & ~fit["model"].isin(skip)].reset_index(drop=True)

    # Leave out models run on older data: comparing them with fresh results would mislead.
    current = data_version(client)
    versions = fit["data_version"] if "data_version" in fit else pd.Series("", index=fit.index)
    stale = fit.loc[versions.fillna("") != current, "model"].tolist()
    fit = fit[~fit["model"].isin(stale)].reset_index(drop=True)
    results = results[results["model"].isin(fit["model"])]
    if results.empty:
        raise UserError(f"No models have been run on target '{target}' with the current data yet"
                         + (f" ({', '.join(stale)} ran on older data; re-run them)." if stale else "."))
    models = [m for m in fit["model"] if m in set(results["model"])]
    fit = fit.merge(weekly_holdout(client, target, models), on="model", how="left")
    fit["grain"] = fit["grain"].fillna("daily") if "grain" in fit else "daily"     # results saved before grain existed

    be = break_even(client, target)["value"] or BREAKEVEN
    rows = []
    for campaign, g in results.groupby("campaign"):
        g = g.set_index("model").reindex([m for m in models if m in set(g["model"])])
        est, lo, hi = g["mroi"], g["mroi_low"], g["mroi_high"]
        agreement, evidence, pays_back = _labels(est, lo, hi, target == "revenue", be)
        row = {"target": target, "data_version": current, "campaign": campaign,
               "platform": g["platform"].iloc[0], "models": len(g),
               "mroi_min": est.min(), "mroi_max": est.max(), "ranges_overlap": bool(lo.max() <= hi.min()),
               "agreement": agreement, "evidence": evidence, "pays_back": pays_back, "break_even": be}
        for m in g.index:
            row.update({f"{m}_roi": g.at[m, "roi"], f"{m}_mroi": est[m],
                        f"{m}_mroi_low": lo[m], f"{m}_mroi_high": hi[m]})
        rows.append(row)

    comparison = pd.DataFrame(rows)
    if save:
        save_rows(comparison, client, "model_comparison", keys=("target",))   # other targets are kept
    return target, models, results, fit, comparison, stale


def truth_scores(client, results):
    """Demo only: how close each model gets to the true average and marginal ROIs, whether it ranks
    the campaigns in the right order (what moving money depends on), and how wide its ranges are.
    Models that save what their priors alone say (Models 3-4) also get a "<model> (prior only)" row
    ("(prior incl. lift test)" / "(default prior)" for Meridian, see _prior_label):
    a model whose ranges catch the truth no better than its assumptions did hasn't shown much."""
    true_avg, true_next = answer_key(client), answer_key(client, "true_mroi")
    if not true_avg:
        return None

    def score(r, name, prefix=""):
        row = {"model": name}
        for label, est, truth in [("avg", "roi", true_avg), ("next_$", "mroi", true_next)]:
            mid, lo, hi = r[prefix + est], r[prefix + est + "_low"], r[prefix + est + "_high"]
            t = r["campaign"].map(truth)
            ok = t.notna()
            row[f"{label}_error"] = (mid - t).abs()[ok].mean()
            row[f"{label}_error_%"] = ((mid - t).abs() / t)[ok].mean()
            row[f"{label}_inside"] = f"{int(((t >= lo) & (t <= hi))[ok].sum())} of {int(ok.sum())}"
            row[f"{label}_rank_match"] = mid[ok].rank().corr(t[ok].rank())        # Spearman rank correlation
            row[f"{label}_range_width"] = ((hi - lo) / mid.abs())[ok].median()    # range width / estimate
        return row

    rows = []
    for model, r in results.groupby("model"):
        rows.append(score(r, model))
        if "prior_roi" in r and r["prior_roi"].notna().all():
            rows.append(score(r, f"{model} {_prior_label(model)}", prefix="prior_"))
    return pd.DataFrame(rows).set_index("model")


# Meridian puts a lift test INTO the campaign's prior (Model 3 learns from it like data), so its calibrated
# run's "prior" already contains the test; its uncalibrated twin's prior is the default one (stats review
# 2026-12-20 #4). Labels make the rows comparable: "(default prior)" is like-for-like across models.
PRIOR_HAS_TESTS = {"meridian_mmm"}


def _prior_label(model):
    if model in PRIOR_HAS_TESTS:
        return "(prior incl. lift test)"
    if model.startswith("meridian_mmm_uncalibrated"):
        return "(default prior)"
    return "(prior only)"


def rerun_command(model, client, target):
    """The command that re-runs a model (Model 3's variants share one file, with options)."""
    variants = {"pymc_mmm": "pymc_mmm {c} {t} --full", "pymc_mmm_uncalibrated": "pymc_mmm {c} {t} --full --uncalibrated",
                "meridian_mmm": "meridian_mmm {c} {t} --full",
                "meridian_mmm_uncalibrated": "meridian_mmm {c} {t} --full --uncalibrated"}
    return "python -m src.measurement." + variants.get(model, model + " {c} {t}").format(c=client, t=target)


def weekly_holdout(client, target, models):
    """Hidden-period accuracy on the SAME full Monday-Sunday weeks for every model, so daily and
    weekly models are scored alike (weekly totals smooth out day-to-day noise, so a weekly model
    would otherwise look about twice as accurate for no real reason). Uses only full weeks that
    every model was hidden from. Returns model, holdout_weekly_mape, holdout_weeks."""
    empty = pd.DataFrame({"model": models, "holdout_weekly_mape": np.nan, "holdout_weeks": 0})
    try:
        p = load_table(client, "model_predictions")
    except FileNotFoundError:
        return empty
    p = p[(p["target"] == target) & p["model"].isin(models)].copy()
    p["week"] = p["date"].dt.to_period("W").dt.start_time
    weekly, eligible = {}, None
    for model, g in p.groupby("model"):
        w = g.groupby("week").agg(actual=("actual", "sum"), predicted=("predicted", "sum"),
                                  days=("date", "nunique"), hidden=("is_holdout", "all"))
        full = w["days"].eq(7) | w["days"].eq(1) & (len(w) == g["date"].nunique())   # daily rows, or weekly rows
        weeks = set(w.index[full & w["hidden"].astype(bool)])
        eligible = weeks if eligible is None else eligible & weeks
        weekly[model] = w
    if not eligible:
        return empty
    weeks = sorted(eligible)
    return pd.DataFrame([{"model": m, "holdout_weeks": len(weeks),
                          "holdout_weekly_mape": float((abs(w.loc[weeks, "predicted"] - w.loc[weeks, "actual"])
                                                        / w.loc[weeks, "actual"]).mean())}
                         for m, w in weekly.items()])


def simple_guess_holdout(client, target, models):
    """The yardstick for the hidden-weeks scores: a forecast that just repeats the average of the 13 full
    weeks before the hidden weeks, scored on the SAME weeks as weekly_holdout (the same idea as the
    real-brands benchmark). A model that can't beat it hasn't learned much about the weeks it never saw.
    Returns {"error", "weeks"} or None when there aren't enough weeks."""
    scores = weekly_holdout(client, target, models)
    if scores["holdout_weeks"].max() == 0:
        return None
    try:
        p = load_table(client, "model_predictions")
    except FileNotFoundError:
        return None
    p = p[(p["target"] == target) & p["model"].isin(models)].copy()
    p["week"] = p["date"].dt.to_period("W").dt.start_time
    # actual weekly totals, from the model with daily rows if there is one (complete weeks only)
    g = p[p["model"] == p.groupby("model")["date"].nunique().idxmax()]
    w = g.groupby("week").agg(actual=("actual", "sum"), days=("date", "nunique"), hidden=("is_holdout", "all"))
    w = w[w["days"].eq(7) | (w["days"].eq(1) & (len(w) == g["date"].nunique()))]
    hidden = w[w["hidden"].astype(bool)].tail(int(scores["holdout_weeks"].max()))
    before = w[w.index < hidden.index.min()].tail(13)
    if len(before) < 13 or hidden.empty:
        return None
    return {"error": float((abs(before["actual"].mean() - hidden["actual"]) / hidden["actual"]).mean()),
            "weeks": len(hidden)}


def experiment_check(client, results, target, fit=None):
    """Lift tests on record vs each model, using the yardstick each kind of test measures:
      holdout        -> what the MODEL says that holdout would lose (model_lift_tests: spend set to 0 in the
                        test's weeks, result lost in those weeks / spend removed); older saved results without
                        it fall back to the model's credit in those weeks, then to its average ROI
                        (test ROI = extra result / spend in the test)
      budget change  -> the model's NEXT-DOLLAR ROI (test ROI = extra result / spend change)
    A rough check: the test covers a few weeks, the model the whole period. Labels:
      consistent / too low / too high, "(weak)" when the model's range is wider than its estimate,
      and "used to calibrate (not independent)" when the model learned from this very test.
    Tests without a known type are listed but not judged. None if the client has no lift tests."""
    try:
        tests = load_table(client, "lift_tests")
    except FileNotFoundError:
        return None
    tests = tests[tests["target"] == target]
    if tests.empty:
        return None
    calibrated = {}
    if fit is not None and "calibrated_on" in fit:
        calibrated = {m: set(str(c).split(",")) for m, c in zip(fit["model"], fit["calibrated_on"].astype("string").fillna(""))}
    window_credit = _credit_in_window(client, results["model"].unique(), target)
    predicted = _predicted_holdouts(client, target)
    rows = []
    for _, t in tests.iterrows():
        kind = t.get("test_type")
        budget = kind == "budget_change"
        base = abs(t["spend_change"]) if budget else t["spend_in_test"]
        roi = t["incremental_result"] / base if budget else t["incremental_result"] / t["spend_in_test"]
        margin = Z90 * t["standard_error"] / base                       # 90%, like the models
        est, lo, hi = ("mroi", "mroi_low", "mroi_high") if budget else ("roi", "roi_low", "roi_high")
        same_weeks = not budget and window_credit is not None
        has_prediction = not budget and any((m, t["test_id"]) in predicted for m in results["model"].unique())
        row = {"test": t["test_id"], "campaign": t["campaign"],
               "type": "budget change" if budget else ("holdout" if kind == "holdout" else "unknown"),
               "compared_with": ("next-dollar ROI" if budget else
                                 "what the model says the test would lose" if has_prediction else
                                 "model's ROI in the same weeks" if same_weeks else "average ROI (whole period)"),
               "test_roi": roi, "test_range": f"{roi - margin:.2f}-{roi + margin:.2f}"}
        for model, r in results[results["campaign"] == t["campaign"]].groupby("model"):
            r = r.iloc[0]
            m_est, m_lo, m_hi = r[est], r[lo], r[hi]
            if not budget and (model, t["test_id"]) in predicted:
                # The model's own prediction of what this holdout loses (stats review 2026-12-20 #2).
                m_est, m_lo, m_hi = predicted[(model, t["test_id"])]
            elif same_weeks and r["roi"]:
                # What the model credits this campaign over the test's own days, per $ spent then;
                # its range is scaled in proportion to the model's whole-period range.
                m_est = window_credit(model, t["campaign"], t["start_date"], t["end_date"])
                m_lo, m_hi = m_est * r["roi_low"] / r["roi"], m_est * r["roi_high"] / r["roi"]
            row[f"{model}_roi"] = m_est
            if t["test_id"] in calibrated.get(model, set()):
                verdict = "used to calibrate (not independent)"
            elif row["type"] == "unknown":
                verdict = "not judged (test type unknown)"
            else:
                # How far the model's ESTIMATE is from the test, in the test's own standard errors.
                distance = (m_est - roi) / (margin / Z90)
                if roi - margin <= m_est <= roi + margin:
                    verdict = "consistent"
                elif m_hi >= roi - margin and m_lo <= roi + margin:
                    # Ranges overlap but the estimate lies outside the test's range.
                    verdict = f"ranges overlap, estimate {abs(distance):.1f} test SEs too {'high' if distance > 0 else 'low'}"
                else:
                    verdict = "too low" if m_hi < roi - margin else "too high"
                if m_hi - m_lo > abs(m_est):
                    verdict += " (weak)"
            row[f"{model}_says"] = verdict
        rows.append(row)
    return pd.DataFrame(rows)


def _predicted_holdouts(client, target):
    """{(model, test_id): (estimate, low, high)} from model_lift_tests: what each model predicts a holdout
    test would lose while the campaign is off, per $ not spent. Empty when no model has saved them yet."""
    try:
        table = load_table(client, "model_lift_tests")
    except FileNotFoundError:
        return {}
    table = table[table["target"] == target]
    return {(m, t): (e, lo, hi) for m, t, e, lo, hi in
            zip(table["model"], table["test_id"], table["roi"], table["roi_low"], table["roi_high"])}


def _credit_in_window(client, models, target):
    """A function (model, campaign, start, end) -> what the model credits the campaign over those
    days divided by the campaign's spend on those days, from model_decomposition and ads_daily.
    None if the decomposition isn't available."""
    try:
        decomposition = load_table(client, "model_decomposition")
        ads = load_table(client, "ads_daily")
    except FileNotFoundError:
        return None
    decomposition = decomposition[(decomposition["target"] == target) & decomposition["model"].isin(models)]

    def credit(model, campaign, start, end):
        days = lambda d: d["date"].between(pd.Timestamp(start), pd.Timestamp(end))
        part = decomposition[(decomposition["model"] == model) & (decomposition["component"] == campaign)]
        spend = ads.loc[(ads["campaign"] == campaign) & days(ads), "spend"].sum()
        return part.loc[days(part), "contribution"].sum() / spend if spend else float("nan")
    return credit


def summary_sentence(comparison, fit):
    """One plain-English line built from the actual numbers."""
    n = len(comparison)
    agree = comparison["agreement"].eq("agree")
    weak_agree = (agree & comparison["evidence"].eq("weak")).sum()
    parts = [f"{agree.sum()} of {n} campaigns agree" + (f" ({weak_agree} of them on weak evidence)" if weak_agree else ""),
             f"{comparison['agreement'].eq('partly').sum()} partly", f"{comparison['agreement'].eq('disagree').sum()} disagree"]
    if comparison["agreement"].eq("only one model").all():
        parts = ["only one model has been run, so there is nothing to compare yet"]
    text = "Summary: " + ", ".join(parts) + "."
    if comparison["pays_back"].ne("").any():
        pb = comparison["pays_back"].value_counts()
        text += (f" Next dollar pays back: yes for {pb.get('yes', 0)}, no for {pb.get('no', 0)}, "
                 f"uncertain for {pb.get('uncertain', 0)}.")
    spread = fit["holdout_mape"].max() - fit["holdout_mape"].min()
    text += (f" Hidden-days accuracy differs by only {spread:.1%} between models, so fit alone can't say which ROIs are right."
             if len(fit) > 1 and spread < 0.01 else "")
    return text + " No model is picked as 'best'."


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    client = client_from_command_line()
    target, models, results, fit, comparison, stale = compare(client, target_from_command_line())
    for m in stale:
        print(f"\nNote: '{m}' was run on an older version of the data, so it is left out. "
              f"Re-run it:  {rerun_command(m, client, target)}")

    _, target_info = choose_target(client, target)
    table = comparison[["campaign"]].copy()
    for m in models:
        r = results[results["model"] == m].set_index("campaign").reindex(comparison["campaign"])
        if target_info["is_money"]:
            table[f"{m}_next_$"] = r["mroi"].to_numpy()
            table[f"{m}_range"] = [f"{a:.2f}-{b:.2f}" for a, b in zip(r["mroi_low"], r["mroi_high"])]
        else:
            # Counts (orders, leads...): show the cost of one more result; a higher ROI means a lower cost.
            cost, low, high = cost_per_result(r["mroi"], r["mroi_low"], r["mroi_high"])
            show = lambda x: "n/a" if pd.isna(x) else f"{x:,.0f}"
            table[f"{m}_next_cost"] = [show(x) for x in cost]
            table[f"{m}_range"] = [f"{show(a)}-{show(b)}" for a, b in zip(low, high)]
    table["agreement"] = comparison["agreement"].to_numpy()
    table["evidence"] = comparison["evidence"].to_numpy()
    if target == "revenue":
        table["pays_back"] = comparison["pays_back"].to_numpy()

    unit = (f"{target_info['result_name']} from the NEXT $1 of spend" if target_info["is_money"]
            else f"$ cost of one more {target_info['result_name']}")
    print(f"\n=== Model comparison: {client} (target: {target}; {unit}) ===")
    print(table.round(2).to_string(index=False))
    kinds = results.drop_duplicates("model").set_index("model")["range_type"]
    print("Ranges (all 90%): " + "; ".join(f"{m} = {kinds[m]}" for m in models))

    print("\n=== Prediction accuracy (hidden last days) ===")
    weeks = int(fit["holdout_weeks"].max()) if fit["holdout_weeks"].notna().any() else 0
    print(fit[["model", "grain", "holdout_weekly_mape", "holdout_mape", "r2"]]
          .assign(holdout_weekly_mape=lambda d: (d["holdout_weekly_mape"] * 100).round(1).astype(str) + "%",
                  holdout_mape=lambda d: (d["holdout_mape"] * 100).round(1).astype(str) + "% (own grain)",
                  r2=lambda d: d["r2"].round(3))
          .rename(columns={"holdout_weekly_mape": f"error, same {weeks} full weeks", "holdout_mape": "error, own hidden days"})
          .to_string(index=False))
    print("Compare models on the 'same full weeks' column: every model is scored on the same hidden weeks.")

    scores = truth_scores(client, results) if target == "revenue" else None
    if scores is not None:
        print("\n=== Versus the answer key (demo data only; rank_match 1.0 = campaigns in the right order) ===")
        print(scores.round(2).to_string())

    experiments = experiment_check(client, results, target, fit)
    if experiments is not None:
        print("\n=== Lift tests vs the models (holdout: what the model says going dark loses; budget change: next-dollar ROI) ===")
        print(experiments.round(2).to_string(index=False))

    print("\n" + summary_sentence(comparison, fit))
