"""
benchmark_heusch.py: test TrueMix's models on data we did NOT design (a dev tool, not a module).

Source: Heusch (2026), arXiv 2608.21130. His notebook creates weekly sales and spend for PLA
(Google Shopping), Meta and TV, with a known true effect. Plan and pass marks, written before any
run: docs/benchmarks/2026-12-13-heusch-plan.md.

Set-up: download generate_synthetic_mmm_data.ipynb from github.com/niklas-heusch/mmm-materials into
benchmarks/heusch/source/ (kept on this PC only; not copied into the repository).

What it does:
  1. Runs the notebook's own functions: the published file ("ref") and 10 new versions ("v01".."v10")
     in which every random process gets its own random numbers.
  2. Saves each as a client in benchmarks/heusch/clients/, through the standard tables. Each week is
     spread evenly over its 7 days (the tables are daily) and "grain": "weekly" tells every model to
     add the days back up, so the models see exactly the original weekly numbers.
  3. Runs Models 1, 2 and 3 (without and with lift test LT-001) and scores them against the truth.

Run from the project folder:  python -m src.benchmark_heusch [--switch-off] [--only ref,v01] [--score]
                              python -m src.benchmark_heusch --meridian [--inputs calendar] [--only v01]
--meridian runs Model 4 (Google Meridian) with and without LT-001 (plan: docs/benchmarks/2026-12-20-meridian-heusch-plan.md).
--switch-off removes the data's problems one at a time (plan: docs/benchmarks/2026-12-13-switch-off-plan.md).
Already finished runs are skipped, so it can be stopped and restarted. --score only scores.
"""

import contextlib
import hashlib
import io
import json
import sys
from functools import partial

import numpy as np
import pandas as pd

import src.core.paths as paths
from src.core.errors import UserError
from src.core.tables import load_table, save_table

ROOT = paths.PROJECT_ROOT / "benchmarks" / "heusch"
NOTEBOOK = ROOT / "source" / "generate_synthetic_mmm_data.ipynb"
NOTEBOOK_SHA = "6b540a2f71a326ad40533a34cb59a15048a3f9157e53de1c805bb1866677e9f5"                                   # the exact version that was read and checked
SUMMARY = paths.PROJECT_ROOT / "docs" / "benchmarks" / "2026-12-13-heusch-results.csv"
FIRST_MONDAY = "2023-01-02"
CHANNELS = {"pla": ("google_ads", "PLA_Shopping"), "meta": ("meta_ads", "Meta_Ads"), "tv": ("tv", "TV")}
MONEY = 1000                                                # the notebook is in thousands of euros
TEST_STARTS, TEST_WEEKS, POST_WEEKS, NOISE_SHARE = [20, 55, 100, 140], 4, 8, 0.01
VERSIONS = ["ref"] + [f"v{i:02d}" for i in range(1, 11)]
INPUTS = ["calendar", "price"]                              # how promotions reach the models (see the plan)
SWITCH_OFF = ["perfect", "steady", "both"]                  # true promotions / spend that doesn't react / both
SWITCH_SUMMARY = SUMMARY.with_name("2026-12-13-switch-off-results.csv")
MODELS = ["regression", "ridge", "pymc_mmm_uncalibrated", "pymc_mmm"]
# Model 4 (2026-12-20; plan docs/benchmarks/2026-12-20-meridian-heusch-plan.md): run with --meridian.
MERIDIAN_MODELS = ["meridian_mmm_uncalibrated", "meridian_mmm"]
MERIDIAN_SUMMARY = SUMMARY.with_name("2026-12-20-meridian-heusch-results.csv")
PRIOR_ROWS = {"pymc_mmm_uncalibrated": "priors alone", "meridian_mmm_uncalibrated": "Meridian priors alone"}


# ---------------------------------------------------------------
# 1) The notebook's data
# ---------------------------------------------------------------

def notebook_functions():
    """Load the notebook's function cells (never its file-writing cells)."""
    if not NOTEBOOK.exists():
        raise SystemExit(f"Missing {NOTEBOOK}. See the set-up note at the top of this file.")
    raw = NOTEBOOK.read_bytes()
    if hashlib.sha256(raw).hexdigest() != NOTEBOOK_SHA:
        raise SystemExit("The notebook differs from the version that was checked; review it before running it.")
    cells = ["".join(c["source"]) for c in json.loads(raw)["cells"]]
    space = {}
    for i in (1, 3, 5, 7, 9, 11, 14):
        exec(cells[i].split("synthetic_dataset, quarterly_multipliers")[0], space)
    return space


def make_dataset(version, steady=False):
    """One dataset plus its control / go-dark universes. "ref" = the published file exactly.
    steady: spend no longer reacts to promotions, past quarters or recent sales."""
    nb = notebook_functions()
    seed = 42
    if version != "ref":
        seed = 1000 * int(version[1:])
        for k, name in enumerate(["generate_base_sales", "generate_measurement_errors",
                                  "generate_traditional_marketing_spend", "generate_roi_driven_pla_spend"]):
            nb[name] = partial(nb[name], random_state=seed + k)       # separate random numbers for each process
    if steady:
        nb["generate_quarterly_budget_adjustments"] = partial(nb["generate_quarterly_budget_adjustments"], sensitivity=0)
        plan, bid = nb["generate_traditional_marketing_spend"], nb["generate_roi_driven_pla_spend"]
        quiet = ["none"] * nb["N_WEEKS"]                              # spend planners don't see promotions coming
        nb["generate_traditional_marketing_spend"] = lambda n, season, promos, quarters: plan(n, season, quiet, quarters)
        nb["generate_roi_driven_pla_spend"] = lambda sales, season, promos, quarters: bid(sales, season, quiet, quarters,
                                                                                          roi_sensitivity=0)
    data, _, _ = nb["build_dataset"](nb["N_WEEKS"])
    windows = [(s, s + TEST_WEEKS - 1) for s in TEST_STARTS]
    control, dark = nb["create_parallel_universes"](data, windows, noise_seed=seed + 9 if version != "ref" else 42)
    return nb, data, control, dark


def true_next_dollar(nb, data, channel, weeks=13):
    """The true return on 10% more spend in the last 13 weeks (the same replay Model 3 uses)."""
    cfg = nb["CHANNEL_CONFIGS"][channel]
    effect = lambda s: cfg["coefficient"] * nb["logistic_saturation"](
        nb["geometric_adstock"](s, cfg["adstock_rate"], nb["L_MAX"]), cfg["saturation_lambda"])
    spend = data[f"{channel}_spend"].to_numpy()
    more = spend.copy()
    more[-weeks:] *= 1.1
    return float((effect(more) - effect(spend)).sum() / (more - spend).sum())


# ---------------------------------------------------------------
# 2) Saved as TrueMix clients
# ---------------------------------------------------------------

def client_name(version, how):
    return f"{version}_{how}"


def make_client(version, how):
    client = client_name(version, how)
    root = paths.CLIENTS_DIR / client
    nb, data, control, dark = make_dataset(version, steady=how in ("steady", "both"))
    (root / "data" / "_truth").mkdir(parents=True, exist_ok=True)
    (root / "settings.json").write_text(json.dumps({"profile": "ecommerce", "target": "revenue", "grain": "weekly"}))

    mondays = pd.date_range(FIRST_MONDAY, periods=len(data), freq="7D")
    days = pd.DatetimeIndex(np.repeat(mondays, 7)) + pd.to_timedelta(np.tile(np.arange(7), len(data)), "D")
    daily = lambda weekly: np.repeat(np.asarray(weekly, dtype=float), 7) / 7 * MONEY

    blank = {c: np.nan for c in ["impressions", "clicks", "conversions", "conv_value"]}
    save_table(pd.concat([pd.DataFrame({"date": days, "platform": p, "campaign": c, "spend": daily(data[f"{k}_spend"]),
                                        **blank}) for k, (p, c) in CHANNELS.items()]), client, "ads_daily")
    save_table(pd.DataFrame({"date": days, "platform": "site", "sessions": np.nan, "users": np.nan,
                             "transactions": np.nan, "revenue": daily(data["total_sales"])}), client, "site_daily")

    # Promotions: only what is OBSERVED. Discount = how far the observed price is below normal (1.0).
    discount = np.clip(1 - data["observed_promotional_price_level"], 0, None) * 100
    if how in ("perfect", "both"):
        discount = data["true_discount_rate"] * 100                       # switch-off test: the true promotions
    elif how in ("calendar", "steady"):
        discount = discount.where(data["observed_promotion_dummy"] == 1, 0)
    events = pd.DataFrame({"date": days, "event_type": "promotion", "name": "promotion", "value": np.repeat(discount, 7)})
    save_table(events[events["value"] > 0], client, "marketing_events")

    tests, noise = [], 2 * NOISE_SHARE * data["total_sales"].mean()      # opposite noise on both groups
    for n, start in enumerate(TEST_STARTS, 1):
        in_test = data["week"].between(start, start + TEST_WEEKS - 1)
        counted = data["week"].between(start, start + TEST_WEEKS - 1 + POST_WEEKS)
        spend = data.loc[in_test, "pla_spend"].sum() * MONEY
        lift = (control["sales"] - dark["sales"])[counted].sum() * MONEY
        tests.append({"test_id": f"LT-00{n}", "platform": "google_ads", "campaign": "PLA_Shopping",
                      "start_date": mondays[start - 1], "end_date": mondays[start - 1] + pd.Timedelta(days=7 * TEST_WEEKS - 1),
                      "target": "revenue", "test_type": "holdout", "spend_in_test": spend, "spend_change": -spend,
                      "incremental_result": lift, "standard_error": noise * MONEY * np.sqrt(counted.sum()),
                      "method": "go-dark geo test"})
    save_table(pd.DataFrame(tests), client, "lift_tests")

    truth = [{"platform": p, "campaign": c, "true_roi": float(data[f"{k}_effect"].sum() / data[f"{k}_spend"].sum()),
              "true_mroi": true_next_dollar(nb, data, k)} for k, (p, c) in CHANNELS.items()]
    (root / "data" / "_truth" / "truth.json").write_text(json.dumps({"campaigns": truth}, indent=2))
    return client


# ---------------------------------------------------------------
# 3) Run and score
# ---------------------------------------------------------------

def run_models(client, models=MODELS):
    """Run the models not yet done for this client; status.json records which passed or refused."""
    from src.measurement import pymc_mmm, regression, ridge
    log = paths.CLIENTS_DIR / client / "status.json"
    status = json.loads(log.read_text()) if log.exists() else {}
    for name in models:
        if name in status:
            continue
        with contextlib.redirect_stdout(io.StringIO()):
            if name in MERIDIAN_MODELS:
                from src.measurement import meridian_mmm
                started = __import__("time").time()
                try:
                    _, job, inputs, report, draws, d, fails = meridian_mmm.run_with_rules(
                        client, "revenue", "full", calibrated=name == "meridian_mmm", say=lambda *_: None)
                    # Refused runs are saved too (test folder), marked, and never scored as results.
                    meridian_mmm.save_results(job, inputs, report, draws, d)
                    status[name] = {"fails": fails, "target_accept": job["target_accept"], "run": job["mode"],
                                    "divergences": d["divergences"], "rhat_max": d["rhat_max"],
                                    "minutes": round((__import__("time").time() - started) / 60, 1)}
                except (RuntimeError, UserError) as problem:               # crashed: nothing to score
                    status[name] = {"fails": [f"crashed: {str(problem).splitlines()[0]}"], "crashed": True}
            elif name in ("regression", "ridge"):
                try:
                    (regression if name == "regression" else ridge).fit(client, "revenue")
                    status[name] = {"fails": []}
                except UserError as problem:                     # the model itself refused; nothing was saved
                    status[name] = {"fails": [str(problem)]}
            else:
                run = "long" if name.endswith("_long") else "full"          # "_long": same model, more draws
                model, info, fails = pymc_mmm.run_with_rules(client, "revenue", run,
                                                             calibrated=name.removesuffix("_long") == "pymc_mmm")
                model["name"] = name
                # Refused runs are saved too (this is a test folder), but marked, and never scored as results.
                pymc_mmm.save_results(model, info["seconds"], info["memory"], info["d"], info["target_accept"])
                status[name] = {"fails": fails, "conflicts": pymc_mmm.prior_data_conflicts(model),
                                "target_accept": info["target_accept"]}
        log.write_text(json.dumps(status, indent=2))
        print(f"  {client:14s} {name:22s} {'ok' if not status[name]['fails'] else 'REFUSED: ' + '; '.join(status[name]['fails'])}",
              flush=True)


def score(modes=INPUTS):
    """One row per dataset, input, model and campaign: estimate, range and truth."""
    from src.measurement.common import answer_key
    from src.measurement.compare import weekly_holdout
    rows = []
    for version in VERSIONS:
        for how in modes:
            client = client_name(version, how)
            log = paths.CLIENTS_DIR / client / "status.json"
            if not log.exists():
                continue
            status, results = json.loads(log.read_text()), load_table(client, "model_results")
            hidden = weekly_holdout(client, "revenue", list(status)).set_index("model")["holdout_weekly_mape"]
            avg, nxt = answer_key(client), answer_key(client, "true_mroi")
            for _, r in results.iterrows():
                base = {"version": version, "input": how, "campaign": r["campaign"],
                        "true_roi": avg[r["campaign"]], "true_mroi": nxt[r["campaign"]]}
                rows.append({**base, "model": r["model"], "refused": bool(status[r["model"]]["fails"]),
                             "hidden_error": hidden[r["model"]],
                             **{k: r[k] for k in ["roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]}})
                if r["model"] in PRIOR_ROWS and r["model"] in status and "prior_roi" in r and pd.notna(r["prior_roi"]):
                    rows.append({**base, "model": PRIOR_ROWS[r["model"]], "refused": False, "hidden_error": np.nan,
                                 **{k: r[f"prior_{k}"] for k in ["roi", "roi_low", "roi_high", "mroi", "mroi_low", "mroi_high"]}})
    return pd.DataFrame(rows)


def summary(s):
    s = s[~s["refused"]].copy()
    for k in ("roi", "mroi"):
        s[f"{k}_err"] = (s[k] - s[f"true_{k}"]).abs()
        s[f"{k}_err%"] = s[f"{k}_err"] / s[f"true_{k}"] * 100
        s[f"{k}_in"] = s[f"true_{k}"].between(s[f"{k}_low"], s[f"{k}_high"]) * 100
        s[f"{k}_width"] = (s[f"{k}_high"] - s[f"{k}_low"]) / s[k].abs()
    return s


def switch_off_effect(scores):
    """Per model and setting: the median error (%), and in how many versions it beats the main test.
    Includes Model 3's refused runs (diagnosis only). A version Model 2 refused counts as not better."""
    s = summary(scores[scores["version"] != "ref"].assign(refused=False))
    err = s.groupby(["model", "version", "input"])["roi_err%"].mean().unstack("input")
    rows = []
    for model, e in err.groupby(level="model"):
        for how in SWITCH_OFF:
            rows.append({"model": model, "setting": how, "main_median_err%": e["calendar"].median(),
                         "median_err%": e[how].median(), "better_in": int((e[how] < e["calendar"]).sum()), "versions": int(e[how].notna().sum())})
    t = pd.DataFrame(rows)
    t["matters"] = (t["median_err%"] <= 0.75 * t["main_median_err%"]) & (t["better_in"] >= 8)
    return t


if __name__ == "__main__":
    switch = "--switch-off" in sys.argv
    paths.CLIENTS_DIR = ROOT / "clients"
    paths.CLIENTS_DIR.mkdir(parents=True, exist_ok=True)
    meridian = "--meridian" in sys.argv
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else (VERSIONS[1:] if switch else VERSIONS)
    inputs = sys.argv[sys.argv.index("--inputs") + 1].split(",") if "--inputs" in sys.argv else INPUTS
    if "--score" not in sys.argv:
        for how in (SWITCH_OFF if switch else inputs):              # input by input: the calendar (pass marks) first
            for version in only:
                client = client_name(version, how)
                if not (paths.CLIENTS_DIR / client / "data" / "_truth" / "truth.json").exists():
                    make_client(version, how)
                run_models(client, MERIDIAN_MODELS if meridian else MODELS)
    scores, out = score(["calendar"] + SWITCH_OFF if switch else INPUTS), SWITCH_SUMMARY if switch else SUMMARY
    if meridian:
        out = MERIDIAN_SUMMARY
    scores.round(4).to_csv(out, index=False)
    s, pd.options.display.width = summary(scores), 220
    s["set"] = np.where(s["version"] == "ref", "published file", "10 new versions")
    table = s.groupby(["set", "input", "model"])[["roi_err", "roi_err%", "roi_in", "roi_width", "mroi_err%", "mroi_in", "hidden_error"]]
    print("\nAll channels (roi_in = % of true values inside the 90% range)\n", table.mean().round(2).to_string())
    by = s[s["set"] != "published file"].groupby(["input", "campaign", "model"])
    print("\nBy channel, new versions\n", by[["true_roi", "roi", "roi_low", "roi_high", "roi_err%", "roi_in", "true_mroi", "mroi", "mroi_in"]].mean().round(2).to_string())
    if switch:
        print("\nDid each switch matter? (Model 3 includes refused runs: diagnosis only)\n", switch_off_effect(scores).round(1).to_string(index=False))
    print("\nRefused runs:", scores[scores["refused"]].drop_duplicates(["version", "input", "model"])[["version", "input", "model"]].values.tolist() or "none")
    print("Saved:", paths.show_path(out))
