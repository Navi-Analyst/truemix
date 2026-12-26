"""
refresh.py: the one-button refresh for a channel manager (CLAUDE.md "Who uses TrueMix").

After new exports are put in clients/<client>/data/, one command does everything, in order:
  1. Data Ops: fix clear errors automatically (identical duplicate rows; logged, can be undone), then publish
     the clean data. If other issues are waiting for a person, the NEW data is not used: the models keep the
     last approved data, and the summary says which issues wait for the analytics team.
  2. Models: Model 1, Model 2, Model 3 (only where PyMC is installed, i.e. not on the free app server) and
     Model 4, Google Meridian (only where its own environment .venv-meridian is set up, and on revenue only).
     A model whose results are already up to date with the data is not run again.
  3. The trust check: lights, the top 3 actions, one plain answer per channel, and the "what if" estimates;
     then the budget planner and the test plan.
  3b. The budget planner: careful shifts within the same total budget (results/budget_plan.csv).
  4. A line in results/refresh_log.csv, which the app's "What to do" page shows.

Run from the project folder:  python -m src.refresh [client] [--no-what-if] [--force]
  --no-what-if  skip the "what if" estimates (saves a few minutes)
  --force       re-run every model even if its results are up to date

Like app.py, this runner ties the modules together; the modules themselves still never import each other.
"""

import contextlib
import io
import sys
from datetime import datetime

import pandas as pd

from src.core.errors import UserError
from src.core.paths import client_from_command_line, client_paths
from src.core.profiles import choose_target
from src.core.tables import data_version, load_table, save_table

MODELS = ("regression", "ridge", "pymc_mmm", "meridian_mmm")
NAMES = {"regression": "Model 1", "ridge": "Model 2", "pymc_mmm": "Model 3", "meridian_mmm": "Model 4"}


def _quiet(fn, *args, **kwargs):
    """Run a step without its detailed printout (the summary at the end says what matters)."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def _up_to_date(client, target):
    """Models whose saved results were made from the current data."""
    try:
        fit = load_table(client, "model_fit")
    except FileNotFoundError:
        return set()
    fit = fit[fit["target"] == target]
    return set(fit.loc[fit["data_version"].astype(str) == data_version(client), "model"])


def refresh(client, target=None, models=MODELS, what_if=True, force=False, say=print):
    from src.data_ops.fixes import auto_fix
    from src.data_ops.pipeline import publish
    from src.measurement import regression, ridge, trust

    # 1. Data Ops
    say(f"Refreshing {client}...")
    fixed = auto_fix(client)
    before = data_version(client)
    published, waiting = _quiet(publish, client)
    changed = data_version(client) != before
    if not published and not (client_paths(client)["standard"] / "ads_daily.csv").exists():
        raise UserError(f"{len(waiting)} data issue(s) need a decision before the first results can be made. "
                        f"Ask your analytics team to run: python -m src.data_ops.pipeline {client}")
    target, _ = choose_target(client, target)
    say(f"  Data: {fixed} clear error(s) fixed automatically; "
        + (("new data published." if changed else "no change since the last refresh.") if published else
           f"{len(waiting)} issue(s) wait for your analytics team, so the last approved data is used."))

    # 1b. Readiness gate (data reliability phase 3): data that fails it reaches no model
    from src.measurement import readiness
    gate = readiness.gate(client, target)
    failed, warned = gate[gate["status"] == "fail"], gate[gate["status"] == "warn"]
    say(f"  Ready to model: {len(gate) - len(failed) - len(warned)} of {len(gate)} checks passed"
        + (f", {len(warned)} to keep in mind ({', '.join(warned['check'])})" if len(warned) else "") + ".")
    if len(failed):
        readiness.require(client, target)          # raises the plain message with every failing check and its fix

    # 2. Models
    current = set() if force else _up_to_date(client, target)
    ran, refused, unchanged, has_pymc = [], [], [], True
    for m in models:
        if m in current:
            unchanged.append(m)
            continue
        say(f"  Running {NAMES.get(m, m)}...")
        try:
            if m in ("regression", "ridge"):
                _quiet((regression if m == "regression" else ridge).fit, client, target)
                ran.append(m)
            elif m == "meridian_mmm":
                from src.measurement import meridian_mmm
                if not meridian_mmm.available():
                    say("    Model 4 isn't set up here; it runs on the analytics team's computer.")
                    continue
                if target != "revenue":
                    say("    Model 4 runs on revenue only for now.")
                    continue
                fails = _quiet(meridian_mmm.fit_and_save, client, target)
                (refused if fails else ran).append(m)
                if fails:
                    say(f"    Model 4 gave no reliable answer this time ({fails[0]}).")
            else:
                try:
                    from src.measurement import pymc_mmm               # not installed on the free app server
                except ImportError:
                    has_pymc = False
                    say("    Model 3 isn't installed here; it runs on the analytics team's computer.")
                    continue
                fails = _quiet(pymc_mmm.fit_and_save, client, target)
                (refused if fails else ran).append(m)
                if fails:
                    say(f"    Model 3 gave no reliable answer this time ({fails[0]}).")
        except UserError as problem:
            refused.append(m)
            say(f"    {NAMES.get(m, m)} gave no answer: {str(problem).splitlines()[0]}")

    if unchanged:
        say(f"  Already up to date (not re-run): {', '.join(NAMES.get(m, m) for m in unchanged)}.")

    # 3. The trust check (and what-ifs, which need Model 3)
    say("  Checking how far the answers can be trusted" + (" and estimating what would help..." if what_if and has_pymc else "..."))
    out = trust.run(client, target, what_if=what_if and has_pymc, say=lambda *_: None)
    # The weeks no model explains become "was this a promotion?" questions (Data Ops; roadmap 3d)
    from src.data_ops import promotions
    from src.core.tables import remove_table
    if published:
        waiting, not_sure = promotions.open_questions(client)
        if waiting or not_sure:
            save_table(promotions.summary_table(waiting, not_sure), client, "promotion_questions")
        else:
            remove_table(client, "promotion_questions")
        if waiting:
            say(f"  {len(waiting)} week(s) to confirm (was there a promotion?): answer them on the Run page.")

    # 3b. The budget planner (reads the saved results only; a second or two)
    from src.planning import optimizer
    try:
        optimizer.run(client, target, say=lambda *_: None)
    except UserError as problem:
        say(f"    No budget plan this time: {str(problem).splitlines()[0]}")

    # 3c. The test plan: one runnable test per channel (reads the saved tables only)
    from src.planning import test_planner
    test_planner.plan(client, target)

    # 4. Log
    row = pd.DataFrame([{"refreshed_at": datetime.now().isoformat(timespec="seconds"), "target": target,
                         "data_updated": published, "auto_fixed": fixed, "waiting_issues": len(waiting),
                         "models_run": ", ".join(ran), "models_refused": ", ".join(refused),
                         "models_unchanged": ", ".join(unchanged),
                         "note": "; ".join(f"{i['check']}: {i['platform']} {'' if pd.isna(i['campaign']) else i['campaign']}".strip()
                                          for i in waiting)}])
    path = client_paths(client)["results"] / "refresh_log.csv"
    log = pd.concat([pd.read_csv(path), row], ignore_index=True) if path.exists() else row
    save_table(log, client, "refresh_log")

    # Summary
    if out["advice"] is not None:
        say("\nWhat to do with each channel:")
        for _, a in out["advice"].iterrows():
            say(f"  {a['campaign']:22s} {a['headline']}")
    if len(out["actions"]):
        say("\nWhat would make these answers surer:")
        for _, a in out["actions"].iterrows():
            say(f"  {a['rank']}. {a['action']}")
    say("\nDone. Open the app's 'What to do' and 'Budget planner' pages for the details: streamlit run app.py")
    return out


if __name__ == "__main__":
    try:
        refresh(client_from_command_line(), what_if="--no-what-if" not in sys.argv, force="--force" in sys.argv)
    except UserError as problem:
        print(f"\n{problem}")
