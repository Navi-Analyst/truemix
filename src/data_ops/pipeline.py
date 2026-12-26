"""
pipeline.py: the Data Ops "refresh button".

One command runs the whole Data Ops module for a client:
  1. Load the latest exports from clients/<client>/data/
  2. Fix clear errors automatically (identical duplicate rows; logged, can be undone), then ask you
     about any other NEW issues (past decisions are remembered and re-applied)
  3. Save the standard tables to clients/<client>/standard/:
       ads_daily.csv, site_daily.csv   clean data for the models
       marketing_events.csv, lift_tests.csv   promotions, experiments (only if the client provides them)
       dq_report.csv, dq_issues.csv    the data-quality report

Safety rule: the clean data is only saved when every issue has a decision.
If you skip (s) an issue, the models keep using the last approved version
instead of data you haven't reviewed.

Run from the project folder:  python -m src.data_ops.pipeline [client]
"""

from src.core.paths import client_from_command_line, show_path
from src.core.tables import remove_table, save_table
from src.data_ops.checks import BLOCKING, run_checks
from src.data_ops.fixes import apply_all_fixes, auto_fix, load_rules, mark_kept, review
from src.data_ops import promotions, pulls
from src.data_ops.load_data import load_client


def publish(client):
    """Apply approved fixes, re-check, and save the standard tables.
    Returns (published, number_of_undecided_issues)."""
    tables, report = load_client(client, remember=True)     # remembers when each new file was first seen
    print("\nLoaded " + pulls.describe(pulls.summary(report)))
    for _, f in pulls.guessed_and_matters(report).iterrows():
        print(f"  Note: {f['file']} doesn't say when it was pulled, so TrueMix uses when it first saw it "
              f"({pulls.to_local(f['pulled_at']):%d %b %Y}). If it's an old export, enter its real pull date on the Run page.")
    rules = load_rules(client)
    clean = apply_all_fixes(tables, rules)
    summary, issues = mark_kept(*run_checks(clean, report), rules)      # kept issues are decided, not open
    undecided = [i for _, i in issues.iterrows() if i["decision"] == "open"]   # includes BLOCKING problems:
    # those can't be kept as is (e.g. a missing exchange rate), so nothing is published until the data is corrected

    # The quality report is always saved, so you can see the current state.
    saved = [save_table(summary, client, "dq_report"), save_table(issues, client, "dq_issues")]
    removed = []
    if not undecided:
        waiting, not_sure = promotions.open_questions(client, clean, rules)     # "was this a promotion?"
        clean = {**clean, "promotion_questions": promotions.summary_table(waiting, not_sure)}
        if waiting:
            print(f"\n{len(waiting)} week(s) to confirm (was there a promotion?): answer them on the Run page. "
                  "Until then the models use the promotions file as it is.")
        for name, table in clean.items():
            if name in ("ads_daily", "site_daily") or len(table):
                saved.append(save_table(table, client, name))
            elif remove_table(client, name):    # the client no longer provides this optional input
                removed.append(name)

    print("\nSaved:")
    for path in saved:
        print(f"  {show_path(path)}")
    for name in removed:
        print(f"Removed: {name}.csv " + ("(the recent days are complete now)" if name == "incomplete_days" else
                                         "(no promotion questions left)" if name == "promotion_questions" else
                                         "(its export is no longer in the data folder, so the models stop using it)"))
    return not undecided, undecided


def refresh(client):
    """Fix clear errors automatically, review the other new issues, then publish."""
    fixed = auto_fix(client)
    if fixed:
        print(f"\nFixed {fixed} clear error(s) automatically (identical duplicate rows). "
              f"Undo: python -m src.data_ops.fixes {client} --undo-automatic")
    review(client)
    published, undecided = publish(client)
    if published:
        print("\nData Ops done: clean data is ready for the models.")
    else:
        blocking = [i for i in undecided if i["check"] in BLOCKING]
        print(f"\nClean data NOT updated: {len(undecided)} issue(s) still need attention:")
        for i in undecided:
            print(f"  - {i['check']}: {i['platform']} {i['campaign'] or ''} {i['detail']}".replace("  ", " "))
        if blocking:
            print(f"{len(blocking)} of them must be corrected in the data itself (e.g. add the missing exchange rates); "
                  "they can't be kept as is.")
        if len(blocking) < len(undecided):
            print("Run this again and answer the others (n = keep as-is is always an option for those).")


if __name__ == "__main__":
    refresh(client_from_command_line())
