"""
fixes.py: suggest a fix for each data-quality issue, ask you to approve it,
and save your decision.

How it works:
  1. Load the data and re-apply every fix you approved before.
  2. Run the checks. For each issue you haven't decided on yet, suggest a fix
     and explain why.
  3. You type y (approve), n (reject: keep the data as-is) or s (skip: ask me next time).
  4. Decisions go to the client's fix_rules.json (re-applied on every load) and
     change_log.csv (a permanent audit trail).

The raw CSV files are NEVER changed. Fixes are applied in memory each time
the data loads, so you can always see and undo what was changed.

Clear errors are fixed automatically, without asking (owner's decision 2026-12-15): today only an
IDENTICAL duplicate row (the same day exported twice). They're logged with decided_by = "automatic"
and can be undone:  python -m src.data_ops.fixes [client] --undo-automatic
(the issues then come back for a person to decide).

Part of the Data Ops module. Usually run through pipeline.py (the refresh button).

Run from the project folder:  python -m src.data_ops.fixes [client]
"""

import json
from datetime import datetime

import pandas as pd

from src.core.paths import client_from_command_line, client_paths, show_path
from src.core.profiles import is_holiday, load_profile
from src.core.schema import columns
from src.data_ops.checks import BLOCKING, SPIKE_WINDOW_DAYS, overall_status, run_checks
from src.data_ops.load_data import load_client
from src.data_ops import promotions

NUMERIC_ADS_COLUMNS = [c for c in columns("ads_daily") if c not in ("date", "platform", "campaign")]
COUNT_COLUMNS = ["impressions", "clicks"]   # whole numbers only


# ---------------------------------------------------------------
# Saving and reading decisions
# ---------------------------------------------------------------

def load_rules(client):
    """All of this client's past decisions (approved and rejected)."""
    path = client_paths(client)["rules"]
    return json.loads(path.read_text()) if path.exists() else []


# The change log's columns, always in this order, so every row lines up with the header.
LOG_COLUMNS = ["id", "check", "platform", "campaign", "date", "problem", "action", "column", "before", "after",
               "reason", "ref", "decision", "decided_by", "decided_at"]


def read_log(client):
    """The change log as a table. Repairs logs written before 2026-12-15, whose lift-test rows carried an
    extra field ('ref', the test ID) that the header didn't have, so those rows didn't line up."""
    import csv
    path = client_paths(client)["log"]
    if not path.exists():
        return pd.DataFrame(columns=LOG_COLUMNS)
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header, out = rows[0], []
    for row in rows[1:]:
        names = header
        if len(row) == len(header) + 1 and "ref" not in header:        # the old lift-test rows
            at = header.index("decision")
            names = header[:at] + ["ref"] + header[at:]
        out.append(dict(zip(names, row)))
    return pd.DataFrame(out).reindex(columns=LOG_COLUMNS).fillna("")


def _write_log(client, log):
    log.reindex(columns=LOG_COLUMNS).to_csv(client_paths(client)["log"], index=False)


def save_decision(client, rules, proposal, decision, decided_by="person"):
    """Add one decision to the client's rules file and change log."""
    paths = client_paths(client)
    record = {**proposal, "decision": decision, "decided_by": decided_by,
              "decided_at": datetime.now().isoformat(timespec="seconds")}
    rules.append(record)
    paths["rules"].write_text(json.dumps(rules, indent=2))
    _write_log(client, pd.concat([read_log(client), pd.DataFrame([record])], ignore_index=True))


def issue_id(issue):
    """A stable name for an issue, so we remember we've already decided on it."""
    date = "" if pd.isna(issue["date"]) else f"{pd.Timestamp(issue['date']):%Y-%m-%d}"
    ref = issue.get("ref", "")
    ref = "" if pd.isna(ref) else ref
    return f"{issue['check']}|{issue['platform']}|{issue['campaign']}|{date}" + (f"|{ref}" if ref else "")


# ---------------------------------------------------------------
# Suggesting fixes
# ---------------------------------------------------------------

def _plain(x):
    """Convert numpy numbers to plain Python numbers so they can be saved as JSON."""
    return x.item() if hasattr(x, "item") else x


def _neighbours(ads, platform, campaign, date):
    """The same campaign's other days within about a week either side."""
    g = ads[(ads["platform"] == platform) & (ads["campaign"] == campaign)]
    near = g[(g["date"] - date).abs() <= pd.Timedelta(days=SPIKE_WINDOW_DAYS // 2)]
    return near[near["date"] != date]


HOLDOUT_WORDS = ("holdout", "hold-out", "hold out", "conversion lift", "brand lift", "go dark", "go-dark",
                 "ghost ad", "control group", "geo lift", "geolift", "matched market")
BUDGET_WORDS = ("budget", "scale", "increase", "decrease", "spend test", "spend change", "doubl", "halv")


def suggest_test_type(method):
    """Guess a lift test's type from its description; None if the words don't say."""
    text = str(method or "").lower()
    if any(w in text for w in HOLDOUT_WORDS):
        return "holdout"
    if any(w in text for w in BUDGET_WORDS):
        return "budget_change"
    return None


def _suggest_test_type_fix(p, issue, lift_tests):
    test = lift_tests[lift_tests["test_id"] == issue["ref"]] if lift_tests is not None else []
    method = test["method"].iloc[0] if len(test) else ""
    guess = suggest_test_type(method)
    p.update(ref=issue["ref"], column="test_type")
    if guess is None:
        p["reason"] = (f"Its method ('{method}') doesn't say which kind of test it was. Add 'holdout' or "
                       f"'budget change' in the Test type column of the export. Until then the test isn't used.")
        return p
    meaning = ("ads were switched off for part of the audience or regions, so it measures what the "
               "campaign earns compared with not running it (it tells us the return per $1)"
               if guess == "holdout" else
               "spend was raised or cut, so it measures what the extra (or saved) money does "
               "(it tells us what the next $1 brings back)")
    p.update(action="set_test_type", after=guess,
             reason=f"Its method says '{method}', which describes a {guess.replace('_', ' ')} test: {meaning}. "
                    f"If that's wrong, answer n: the test is then kept but not used until the type is set "
                    f"in the export.")
    return p


def suggest_fix(issue, ads, profile=None, lift_tests=None):
    """Turn one issue into a proposed fix with a plain-English reason.
    The business profile (holiday calendar) helps judge whether a spike might be real."""
    date = pd.Timestamp(issue["date"]) if not pd.isna(issue["date"]) else None
    p = {"id": issue_id(issue), "check": issue["check"], "platform": issue["platform"],
         "campaign": issue["campaign"], "date": f"{date:%Y-%m-%d}" if date else "",
         "problem": issue["detail"], "action": "none", "column": "", "before": None,
         "after": None, "reason": "No automatic fix for this yet. Review it by hand."}

    if issue.get("code") == "lift_test_type_missing":
        return _suggest_test_type_fix(p, issue, lift_tests)

    if issue["platform"] not in set(ads["platform"]) or date is None:
        return p

    row_mask = ((ads["platform"] == issue["platform"]) & (ads["campaign"] == issue["campaign"])
                & (ads["date"] == date))
    row = ads[row_mask].iloc[0] if row_mask.any() else None
    near = _neighbours(ads, issue["platform"], issue["campaign"], date)

    if issue["check"] == "Duplicate rows":
        p.update(action="drop_duplicate",
                 reason="This day appears twice, which double-counts spend and results. "
                        "Most likely the export was downloaded twice. Keep one copy.")

    elif issue["check"] == "Negative values":
        col = next(c for c in NUMERIC_ADS_COLUMNS if row[c] < 0)
        typical = near[col].median()
        before = row[col]
        if 0.3 * typical <= abs(before) <= 3 * typical:
            after = abs(before)
            reason = (f"{abs(before):,.2f} is a normal size for this campaign (typical {typical:,.2f}), "
                      f"so the minus sign looks like a mistake. Make it positive.")
        else:
            after = 0
            reason = (f"{before:,.2f} doesn't look like a normal day (typical {typical:,.2f}). "
                      f"Set it to 0 so it doesn't distort the model.")
        p.update(action="set_value", column=col, before=_plain(before), after=_plain(after), reason=reason)

    elif issue["check"] == "Clicks > impressions":
        ctr = (near["clicks"] / near["impressions"]).median()
        after = int(round(row["impressions"] * ctr))
        p.update(action="set_value", column="clicks", before=_plain(row["clicks"]), after=after,
                 reason=f"Clicks can't exceed impressions. This campaign's usual click rate is "
                        f"{ctr:.1%}, so estimate clicks as {row['impressions']:,} x {ctr:.1%} = {after:,}.")

    elif issue["check"] == "Spend spikes":
        typical = near["spend"].median()
        ratio = row["spend"] / typical
        if profile and is_holiday(date, profile):
            after = round(typical, 2)
            reason = (f"Spend is {ratio:.1f}x typical, BUT this falls in a holiday period, "
                      f"when real budget pushes are common. If this push was real, answer n to keep it. "
                      f"Otherwise replace it with the typical ${after:,.2f}.")
        elif 0.5 <= (row["spend"] / 10) / typical <= 2:
            after = round(row["spend"] / 10, 2)
            reason = (f"Spend is {ratio:.1f}x typical, and dividing by 10 gives ${after:,.2f}, a normal "
                      f"day for this campaign. This looks like an extra zero typed by mistake.")
        else:
            after = round(typical, 2)
            reason = (f"Spend is {ratio:.1f}x typical. Replace it with the typical ${after:,.2f}, "
                      f"unless you know there was a real budget push that day.")
        p.update(action="set_value", column="spend", before=_plain(row["spend"]),
                 after=_plain(after), reason=reason)

    elif issue["check"] == "Missing dates":
        start, end = issue["detail"].split("no data ")[1].split(" (")[0].split(" to ")
        p.update(action="fill_gap", column=f"{start} to {end}",
                 reason="The models need a value for every day. The campaign was running "
                        "before and after the gap, so this looks like a reporting outage. "
                        "Fill each missing day with a straight-line estimate between the "
                        "days on either side.")
    return p


# ---------------------------------------------------------------
# Applying approved fixes
# ---------------------------------------------------------------

def _fill_gap(ads, rule):
    """Create estimated rows for the missing days by drawing a straight line across the gap."""
    start, end = [pd.Timestamp(d) for d in rule["column"].split(" to ")]
    g = (ads[(ads["platform"] == rule["platform"]) & (ads["campaign"] == rule["campaign"])]
         .drop_duplicates(subset="date").set_index("date").sort_index())
    full = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
    full[NUMERIC_ADS_COLUMNS] = full[NUMERIC_ADS_COLUMNS].astype(float).interpolate(limit_area="inside")

    new = full.loc[start:end]
    new = new[~new.index.isin(g.index)].copy()
    new[COUNT_COLUMNS] = new[COUNT_COLUMNS].round().astype(int)
    new[["spend", "conversions", "conv_value"]] = new[["spend", "conversions", "conv_value"]].round(2)
    new["platform"], new["campaign"] = rule["platform"], rule["campaign"]
    return new.rename_axis("date").reset_index()[ads.columns]


def apply_all_fixes(tables, rules):
    """A copy of the standard tables with every approved fix applied: the ad-table fixes, and
    confirmed lift-test types, and the answers to "was this a promotion?" (promotions.py). A holdout test's
    spend change is filled in (minus the spend it removed). Used by the pipeline, the review and the dashboard, so they always agree."""
    out = {**tables, "ads_daily": apply_fixes(tables["ads_daily"], rules)}
    tests = tables.get("lift_tests")
    if tests is not None and len(tests):
        tests = tests.copy()
        for r in rules:
            if r["decision"] == "approved" and r["action"] == "set_test_type":
                tests.loc[(tests["test_id"] == r["ref"]) & tests["test_type"].isna(), "test_type"] = r["after"]
        holdout = (tests["test_type"] == "holdout") & tests["spend_change"].isna()
        tests.loc[holdout, "spend_change"] = -tests.loc[holdout, "spend_in_test"]
        out["lift_tests"] = tests
    return promotions.apply_answers(out, rules)      # confirmed answers to "was this a promotion?"


def apply_fixes(ads, rules):
    """Return a corrected copy of the ads table with every approved fix applied."""
    ads = ads.copy()
    for r in rules:
        if r["decision"] != "approved" or r["action"] == "none" or r.get("check") == promotions.CHECK:
            continue
        match = ((ads["platform"] == r["platform"]) & (ads["campaign"] == r["campaign"])
                 & (ads["date"] == pd.Timestamp(r["date"])))

        if r["action"] == "drop_duplicate":
            ads = ads.drop(ads[match].index[1:])          # keep the first copy
        elif r["action"] == "set_value":
            # Only change the value if it's still the one we saw, so a corrected
            # re-export from the platform is never overwritten.
            ads.loc[match & (ads[r["column"]] == r["before"]), r["column"]] = r["after"]
        elif r["action"] == "fill_gap":
            ads = pd.concat([ads, _fill_gap(ads, r)], ignore_index=True)

    return ads.sort_values(["platform", "campaign", "date"]).reset_index(drop=True)


# ---------------------------------------------------------------
# The approval loop
# ---------------------------------------------------------------

def _fmt(x):
    """Show whole numbers as 1,844 and decimals as 1,106.62."""
    return f"{x:,}" if isinstance(x, int) else f"{x:,.2f}"


def describe_fix(p):
    """The suggested fix in one plain line (shared by the command line and the app's Run page)."""
    if p["action"] == "set_value":
        return f"change {p['column']} from {_fmt(p['before'])} to {_fmt(p['after'])}"
    if p["action"] == "drop_duplicate":
        return "remove the extra copy"
    if p["action"] == "fill_gap":
        return f"fill in estimated values for {p['column']}"
    if p["action"] == "set_test_type":
        return f"set test {p['ref']}'s type to {p['after'].replace('_', ' ')}"
    return "none available automatically (correct the export file if it matters)"


def pending(client):
    """The issues still waiting for a person, each with its suggested fix: what review() would ask.
    Clear errors (identical duplicate rows) are left out: the refresh fixes those automatically.
    Returns (proposals, number_of_clear_errors_left_for_the_automatic_fix)."""
    tables, report = load_client(client)
    rules = load_rules(client)
    fixed = apply_all_fixes(tables, rules)
    _, issues = run_checks(fixed, report)
    kept = {r["id"] for r in rules if r["decision"] == "rejected"}
    open_issues = [i for _, i in issues.iterrows() if issue_id(i) not in kept]
    profile = load_profile(client)
    proposals = [suggest_fix(i, fixed["ads_daily"], profile, fixed.get("lift_tests"))
                 for i in open_issues if not is_clear_error(i) and i["check"] not in BLOCKING]
    return proposals, sum(is_clear_error(i) for i in open_issues)


def ask(p, number, total):
    print(f"\n--- Fix {number} of {total} " + "-" * 50)
    print(f"Problem : {p['platform']} / {p['campaign'] or '-'} / {p['date'] or '-'}: {p['problem']}")
    print(f"Fix     : {describe_fix(p)}")
    print(f"Why     : {p['reason']}")

    # No automatic fix: you can still acknowledge it ("keep as-is"), so it no longer blocks
    # publishing, or skip it for now. Fix it at the source (the export) if it matters.
    if p["action"] == "none":
        prompt, choices = "Keep as-is? n = yes, keep as-is (acknowledged), s = skip for now: ", {"n", "s"}
    else:
        prompt, choices = "Approve? y = yes, n = no (keep as-is), s = skip for now: ", {"y", "n", "s"}
    while True:
        answer = input(prompt).strip().lower()
        if answer in choices:
            return {"y": "approved", "n": "rejected", "s": "skipped"}[answer]
        print(f"Please type {' or '.join(sorted(choices, reverse=True))} and press Enter.")


def is_clear_error(issue):
    """Errors with only one sensible fix, applied without asking. Today: an identical duplicate row.
    Anything that needs judgement (negative cost, spikes, gaps, different numbers on the same day) waits for a person."""
    return issue["check"] == "Duplicate rows" and "identical copy" in str(issue["detail"])


def auto_fix(client):
    """Fix every clear error that has no decision yet, log it as automatic, and return how many were fixed."""
    tables, report = load_client(client)
    rules = load_rules(client)
    _, issues = run_checks(apply_all_fixes(tables, rules), report)
    decided = {r["id"] for r in rules}
    history = read_log(client)               # an undone automatic fix is left for a person, never re-applied
    decided |= set(history.loc[history["decision"] == "undone", "id"])
    fixed = 0
    for _, issue in issues.iterrows():
        if is_clear_error(issue) and issue_id(issue) not in decided:
            proposal = suggest_fix(issue, apply_all_fixes(tables, rules)["ads_daily"])
            save_decision(client, rules, proposal, "approved", decided_by="automatic")
            fixed += 1
    return fixed


def undo_automatic(client):
    """Remove every automatic fix (they come back as issues for a person) and log the undo. Returns how many."""
    rules = load_rules(client)
    auto = [r for r in rules if r.get("decided_by") == "automatic"]
    if auto:
        paths = client_paths(client)
        paths["rules"].write_text(json.dumps([r for r in rules if r.get("decided_by") != "automatic"], indent=2))
        undone = [{**r, "decision": "undone", "decided_by": "person",
                   "decided_at": datetime.now().isoformat(timespec="seconds")} for r in auto]
        _write_log(client, pd.concat([read_log(client), pd.DataFrame(undone)], ignore_index=True))
    return len(auto)


def mark_kept(summary, issues, rules):
    """Issues a person reviewed and chose to keep (e.g. a real Black Friday push) are decided, not open:
    each issue gets decision "kept" or "open"; each check counts only its open issues in `issues`, the kept
    ones in a new `kept` column, and passes when nothing is left open (2026-12-17, marketing review #4)."""
    kept_ids = {r["id"] for r in rules if r["decision"] == "rejected"}
    issues = issues.copy()
    issues["decision"] = ["kept" if issue_id(i) in kept_ids and i["check"] not in BLOCKING else "open"
                          for _, i in issues.iterrows()]
    open_n = issues[issues["decision"] == "open"].groupby("check").size()
    kept_n = issues[issues["decision"] == "kept"].groupby("check").size()
    summary = summary.copy()
    summary["issues"] = summary["check"].map(open_n).fillna(0).astype(int)
    summary["kept"] = summary["check"].map(kept_n).fillna(0).astype(int)
    summary.loc[summary["issues"] == 0, "status"] = "pass"
    return summary, issues


def fix_history(client):
    """Every issue found in the RAW exports, with what was suggested and decided (for the app's
    "How your data was prepared" page). One row per issue: id, check, platform, campaign, date, problem,
    action, column, before, after, reason, decision (approved / rejected / waiting), decided_by
    (automatic / person), decided_at. The latest decision for an issue wins (the data can be re-exported
    and an issue decided again). Issues with no decision yet carry the suggestion they would get."""
    tables, report = load_client(client)
    _, issues = run_checks(tables, report)
    latest = {r["id"]: r for r in load_rules(client)}            # later decisions overwrite earlier ones
    fixed = apply_all_fixes(tables, load_rules(client))
    rows = []
    for _, issue in issues.iterrows():
        rule = latest.get(issue_id(issue))
        if rule:
            row = {**rule, "decided_by": rule.get("decided_by") or "person"}
        else:
            row = {**suggest_fix(issue, fixed["ads_daily"], load_profile(client), fixed.get("lift_tests")),
                   "decision": "waiting", "decided_by": "", "decided_at": ""}
        rows.append(row)
    cols = ["id", "check", "platform", "campaign", "date", "problem", "action", "column", "before", "after",
            "reason", "decision", "decided_by", "decided_at"]
    return pd.DataFrame(rows).reindex(columns=cols)


def review(client):
    print(f"\nReviewing data for client: {client}")
    tables, report = load_client(client)
    ads = tables["ads_daily"]
    rules = load_rules(client)
    _, issues = run_checks(apply_all_fixes(tables, rules), report)

    # Skip issues you chose to keep. Approved fixes have already removed their issue,
    # so anything still showing (e.g. the data changed and an old fix no longer matches) is asked again.
    kept_as_is = {r["id"] for r in rules if r["decision"] == "rejected"}
    pending = [i for _, i in issues.iterrows() if issue_id(i) not in kept_as_is]
    if not pending:
        print("\nNo new issues to review.")

    decided = 0
    for n, issue in enumerate(pending, start=1):
        fixed = apply_all_fixes(tables, rules)
        proposal = suggest_fix(issue, fixed["ads_daily"], load_profile(client), fixed.get("lift_tests"))
        decision = ask(proposal, n, len(pending))
        if decision != "skipped":
            save_decision(client, rules, proposal, decision)
            decided += 1
        print(f"-> {decision}")

    summary, issues = run_checks(apply_all_fixes(tables, rules), report)
    print("\n=== Data-quality report after your decisions ===")
    print(summary[["check", "status", "issues"]].to_string(index=False))
    kept = sum(r["decision"] == "rejected" for r in rules)
    print(f"\nOverall: {overall_status(summary).upper()}"
          + (f"   ({kept} issue(s) you chose to keep as-is)" if kept else ""))
    if decided:
        paths = client_paths(client)
        print(f"{decided} decision(s) saved to: {show_path(paths['rules'])} and "
              f"{show_path(paths['log'])}")


if __name__ == "__main__":
    import sys
    if "--undo-automatic" in sys.argv:
        n = undo_automatic(client_from_command_line())
        print(f"Undid {n} automatic fix(es). They will be asked again at the next refresh.")
    else:
        review(client_from_command_line())
