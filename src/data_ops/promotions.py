"""
promotions.py: "was this a promotion?" (roadmap 3d, 2026-12-22).

A sale that isn't in the promotions file is the biggest accuracy risk for an e-commerce MMM: the models give the
ads the credit for its sales. So TrueMix asks about the weeks that look wrong, and the person answers from their
own records. TrueMix never decides on its own that a week was a promotion, and never offers a plain "ignore".

Three kinds of question, at most MAX_QUESTIONS in all, the biggest first:
  sales_jump   (at upload) a full week's sales at least 30% above the usual level, more than twice what any rise
               in ad spend explains, with no promotion recorded. Holiday weeks are left out (the models already
               allow for them), and so are weeks with a recorded one-off event.
  unexplained  (after the models) a week every model misses in the same direction (the trust check's
               "unexplained weeks", saved as the table unexplained_weeks).
  sale_no_jump (at upload) a recorded sale week (average discount at least 5 points above a normal week, the
               trust check's rule) whose sales were less than 5% above the usual level.
"The usual level" = the median of the 6 weeks before and after, leaving out sale and holiday weeks.

Answers are saved like fix decisions (fix_rules.json + change_log.csv, check "Promotion gaps") and applied every
time the data loads (apply_answers, called by fixes.apply_all_fixes):
  a promotion  -> the week is added to marketing_events as a promotion (the discount given, else the usual one)
  another event (launch, press, outage, stock-out) -> the week becomes a one-off event (its own control)
  it didn't run / the discount figure is wrong -> that week's promotion rows are taken out
  no / it ran as recorded / the figure is right -> nothing changes; not asked again
  not sure     -> nothing changes; listed as an assumption in "Ready to model?"
Unanswered questions never block anything: the models run on the data as it is.

Part of the Data Ops module. Reads the standard tables (and Measurement's unexplained_weeks table, if any).
"""

import pandas as pd

from src.core.profiles import choose_target, holiday_flags, load_profile
from src.core.tables import load_table

CHECK = "Promotion gaps"
MAX_QUESTIONS = 5
JUMP = 1.30                # sales at least 30% above the usual level
SPEND_SHARE = 0.5          # ... and the sales rise is more than twice the spend rise
QUIET = 1.05               # a sale week with sales under 5% above usual
SALE_WEEK_ABOVE_USUAL = 5  # discount points above the median week (same rule as the trust check)
NEIGHBOURS = 6             # weeks either side for the usual level
MIN_NEIGHBOURS = 4
SERIES_SHARE = 0.25        # promotions on over a quarter of the days = a daily discount figure, not a sale calendar
DEFAULT_DISCOUNT = 15      # used only when a promotion is confirmed without a discount and none is recorded

ANSWERS = {   # answer -> (action, decision)
    "promotion": ("add_promotion", "approved"),
    "event": ("add_event", "approved"),
    "no": ("none", "rejected"),
    "ran": ("none", "rejected"),
    "didnt_run": ("remove_promotion", "approved"),
    "not_sure": ("none", "not_sure"),
}
CHOICES = {   # what each kind of question offers, in order
    "sales_jump": ["promotion", "event", "no", "not_sure"],
    "unexplained_up": ["promotion", "event", "no", "not_sure"],
    "unexplained_down": ["event", "no", "not_sure"],
    "sale_no_jump": ["ran", "didnt_run", "not_sure"],
}
LABELS = {
    "promotion": "Yes, a promotion",
    "event": "Yes, something else",
    "no": "No",
    "ran": "It ran as recorded",
    "didnt_run": "It didn't run",
    "not_sure": "Not sure",
}
SERIES_LABELS = {"ran": "The figure is right", "didnt_run": "No real discount that week"}
KIND_ORDER = ["sales_jump", "unexplained_up", "unexplained_down", "sale_no_jump"]
HEADINGS = {"sales_jump": "Sales jumps with no promotion recorded", "unexplained_up": "Weeks no model explains",
            "unexplained_down": "Weeks no model explains", "sale_no_jump": "Recorded sales with no sales lift"}
SERIES_HEADING = "Recorded discounts with no sales lift: is the figure right?"
EVENT_HINT = {"up": "a launch, press coverage, a price change", "down": "a stock-out, a site outage, a tracking problem"}


def _week(dates):
    return pd.DatetimeIndex(pd.to_datetime(dates)).to_period("W").start_time


def _events(tables):
    events = tables.get("marketing_events")
    if events is None or not len(events):
        return pd.DataFrame(columns=["date", "event_type", "name", "value"])
    events = events.copy()
    events["date"] = pd.to_datetime(events["date"])
    return events


def is_series(events, days):
    """True when the promotions are a daily discount figure (e.g. an average discount on most days), not a sale
    calendar (the sample shop's sales cover 13% of its days)."""
    promo_days = events.loc[events["event_type"] == "promotion", "date"].nunique()
    return days > 0 and promo_days > SERIES_SHARE * days


def usual_discount(events):
    """The usual discount on recorded promotion days (percent), or DEFAULT_DISCOUNT when none is recorded."""
    values = pd.to_numeric(events.loc[events["event_type"] == "promotion", "value"], errors="coerce")
    values = values[values > 0]
    return round(float(values.median()), 1) if len(values) else DEFAULT_DISCOUNT


def weekly_view(tables, target_column, profile):
    """One row per full week: sales, spend, their ratio to the usual level, discount, and flags."""
    site, ads, events = tables["site_daily"], tables["ads_daily"], _events(tables)
    y = site.groupby(pd.to_datetime(site["date"]))[target_column].sum(min_count=1)
    if y.dropna().empty:
        return pd.DataFrame()
    days = pd.date_range(y.index.min(), y.index.max())
    y = y.reindex(days)
    spend = ads.groupby(pd.to_datetime(ads["date"]))["spend"].sum().reindex(days).fillna(0)
    promos = events[events["event_type"] == "promotion"]
    discount = pd.to_numeric(promos["value"], errors="coerce").groupby(promos["date"]).max().reindex(days).fillna(0)
    one_off = days.isin(events.loc[events["event_type"] == "one_off", "date"])
    holiday = holiday_flags(days, profile).to_numpy().any(axis=1) if profile.get("holidays") else [False] * len(days)
    daily = pd.DataFrame({"sales": y, "spend": spend, "discount": discount, "one_off": one_off,
                          "holiday": holiday, "has_promo": days.isin(promos["date"]), "days": y.notna()}, index=days)
    w = daily.groupby(_week(days)).agg(sales=("sales", "sum"), spend=("spend", "sum"), discount=("discount", "mean"),
                                       one_off=("one_off", "any"), holiday=("holiday", "any"),
                                       has_promo=("has_promo", "any"), days=("days", "sum"))
    w = w[w["days"] == 7].copy()
    if w.empty:
        return w
    w["sale"] = w["discount"] >= w["discount"].median() + SALE_WEEK_ABOVE_USUAL
    normal = ~w["sale"] & ~w["holiday"]
    w["usual_sales"] = _usual(w["sales"].where(normal))
    w["usual_spend"] = _usual(w["spend"].where(normal))
    w["sales_ratio"] = w["sales"] / w["usual_sales"]
    w["spend_ratio"] = w["spend"] / w["usual_spend"]
    return w


def _usual(series):
    """The median of the NEIGHBOURS weeks before and after each week (the week itself left out)."""
    shifted = [series.shift(i) for i in range(1, NEIGHBOURS + 1)] + [series.shift(-i) for i in range(1, NEIGHBOURS + 1)]
    near = pd.concat(shifted, axis=1)
    return near.median(axis=1).where(near.notna().sum(axis=1) >= MIN_NEIGHBOURS)


def find(tables, target_column, profile, unexplained=None):
    """Every candidate question (before answers are taken into account), biggest first.
    unexplained: the trust check's unexplained weeks (week, miss), if the models have run."""
    w = weekly_view(tables, target_column, profile)
    if w.empty:
        return []
    events = _events(tables)
    series = is_series(events, int(w["days"].sum()))
    found = []
    rise = (w["spend_ratio"] - 1).clip(lower=0)
    recorded = w["sale"] if series else w["has_promo"]     # a daily discount figure: only its sale weeks count
    jump = ((w["sales_ratio"] >= JUMP) & ((w["sales_ratio"] - 1) * SPEND_SHARE > rise)
            & ~recorded & ~w["holiday"] & ~w["one_off"])
    for week, r in w[jump].iterrows():
        found.append(_question("sales_jump", week, r["sales_ratio"] - 1, r["spend_ratio"] - 1, None, series))
    if unexplained is not None and len(unexplained):
        asked = {q["week"] for q in found}
        for _, u in unexplained.iterrows():
            week = pd.Timestamp(u["week"])
            if week in asked or (week in w.index and (w.loc[week, "one_off"] or (u["miss"] > 0 and w.loc[week, "sale"]))):
                continue
            kind = "unexplained_up" if u["miss"] > 0 else "unexplained_down"
            spend = w.loc[week, "spend_ratio"] - 1 if week in w.index else None
            found.append(_question(kind, week, float(u["miss"]), spend, None, series))
    quiet = w["sale"] & (w["sales_ratio"] < QUIET)
    for week, r in w[quiet].iterrows():
        found.append(_question("sale_no_jump", week, r["sales_ratio"] - 1, r["spend_ratio"] - 1, r["discount"], series,
                               usual=float(w["discount"].median())))
    order = {"sales_jump": 0, "unexplained_up": 0, "unexplained_down": 0, "sale_no_jump": 1}
    return sorted(found, key=lambda q: (order[q["kind"]], -abs(q["change"]) if q["kind"] != "sale_no_jump"
                                        else -q["discount"]))


def _question(kind, week, change, spend_change, discount, series, usual=None):
    week = pd.Timestamp(week)
    spend = "" if spend_change is None or pd.isna(spend_change) else (
        f"ad spend {'up' if spend_change >= 0 else 'down'} {abs(spend_change):.0%}")
    when = f"the week of {week.day} {week:%b %Y}"
    if kind == "sales_jump":
        text = (f"Sales in {when} were {change:.0%} above the usual level" + (f" ({spend})" if spend else "")
                + ", and no promotion is recorded. Was there a sale or discount?")
    elif kind == "unexplained_up":
        text = (f"Sales in {when} were {change:.0%} above what every model expects, and nothing recorded explains "
                "it. Was there a sale or discount, or something else?")
    elif kind == "unexplained_down":
        text = (f"Sales in {when} were {abs(change):.0%} below what every model expects. Was there something "
                f"unusual ({EVENT_HINT['down']})?")
    elif series:
        text = (f"The discount in {when} was higher than usual (average {discount:.1f}%"
                + (f", against a usual {usual:.1f}%" if usual is not None else "") + "), but sales were "
                f"{_vs_usual(change)}. Is the discount figure right?")
    else:
        text = (f"A sale is recorded in {when} (average discount {discount:.1f}%), but sales were "
                f"{_vs_usual(change)}. Did the sale run as recorded?")
    labels = {**LABELS, **(SERIES_LABELS if series and kind == "sale_no_jump" else {})}
    choices = CHOICES[kind]
    return {"id": f"{CHECK}|{kind}|{week:%Y-%m-%d}", "kind": kind, "week": week, "change": float(change),
            "discount": None if discount is None else float(discount), "question": text, "series": series,
            "choices": [(c, labels[c]) for c in choices],
            "why": ("A sale that isn't in your promotions file makes the models give its sales to the ads."
                    if kind in ("sales_jump", "unexplained_up") else
                    "A one-off drop the models don't know about pulls their answers down for the channels that ran."
                    if kind == "unexplained_down" else
                    "A discount figure that's too high makes the models think discounts do less, and give the ads "
                    "more credit in real sale weeks." if series else
                    "A sale recorded but not run makes the models think promotions do less, and give the ads more "
                    "credit in real sale weeks.")}


def _vs_usual(change):
    if abs(change) < 0.005:
        return "the same as the usual level"
    return f"{abs(change):.0%} {'above' if change > 0 else 'below'} the usual level"


def unexplained_weeks(client, target):
    """The trust check's unexplained weeks for this target (empty if the models haven't run)."""
    try:
        u = load_table(client, "unexplained_weeks")
    except FileNotFoundError:
        return pd.DataFrame(columns=["week", "miss"])
    return u[u["target"] == target]


def open_questions(client, tables=None, rules=None):
    """The questions still waiting for an answer, at most MAX_QUESTIONS, biggest first. Uses the data as the next
    refresh would publish it (uploads + approved fixes + earlier answers). Also returns the answers marked
    "not sure", for the readiness warning: (waiting, not_sure_rules)."""
    from src.data_ops.fixes import apply_all_fixes, load_rules
    from src.data_ops.load_data import load_client
    rules = load_rules(client) if rules is None else rules
    if tables is None:
        tables = apply_all_fixes(load_client(client)[0], rules)
    target, info = choose_target(client)
    answered = {r["id"] for r in rules if r.get("check") == CHECK}
    found = find(tables, info["column"], load_profile(client), unexplained_weeks(client, target))
    waiting = [q for q in found if q["id"] not in answered][:MAX_QUESTIONS]       # the biggest are chosen...
    waiting.sort(key=lambda q: (KIND_ORDER.index(q["kind"]), q["week"]))           # ...and shown by date (review #9)
    latest = {r["id"]: r for r in rules if r.get("check") == CHECK}
    not_sure = [r for r in latest.values() if r["decision"] == "not_sure"]
    return waiting, not_sure


def summary_table(waiting, not_sure):
    """The contract table promotion_questions: one row per question waiting or answered "not sure"."""
    rows = [{"week": q["week"], "kind": q["kind"], "question": q["question"], "status": "waiting"} for q in waiting]
    rows += [{"week": pd.Timestamp(r["date"]), "kind": r["ref"], "question": r["problem"], "status": "not_sure"}
             for r in not_sure]
    return pd.DataFrame(rows, columns=["week", "kind", "question", "status"])


def save_answer(client, question, answer, discount=None, note=""):
    """Save one answer like a fix decision. discount: percent off (only for "promotion"; blank = the usual one).
    note: what happened, in the person's words (optional, kept in the change log)."""
    from src.data_ops.fixes import apply_all_fixes, load_rules, save_decision
    from src.data_ops.load_data import load_client
    if answer not in dict(question["choices"]):
        raise ValueError(f"'{answer}' isn't an answer to this question.")
    action, decision = ANSWERS[answer]
    rules = load_rules(client)
    after, reason = "", f"Answered: {dict(question['choices'])[answer]}."
    if action == "add_promotion":
        if discount is None or pd.isna(discount):
            discount = usual_discount(_events(apply_all_fixes(load_client(client)[0], rules)))
            reason += f" No discount given, so TrueMix uses your usual sale discount ({discount:g}%)."
        if not 0 < float(discount) < 100:
            raise ValueError("The discount must be between 0 and 100 (percent off).")
        after = float(discount)
    elif action == "add_event":
        after = f"week_{question['week']:%Y%m%d}"
    if note:
        reason += f" Note: {note.strip()[:200]}"
    proposal = {"id": question["id"], "check": CHECK, "platform": "", "campaign": "",
                "date": f"{question['week']:%Y-%m-%d}", "problem": question["question"], "action": action,
                "column": "", "before": "", "after": after, "reason": reason, "ref": question["kind"]}
    save_decision(client, rules, proposal, decision)
    return proposal


def apply_answers(tables, rules):
    """A copy of the tables with every confirmed answer applied to marketing_events (latest answer per week wins)."""
    latest = {}
    for r in rules:
        if r.get("check") == CHECK:
            latest[r["id"]] = r
    changes = [r for r in latest.values() if r["decision"] == "approved" and r["action"] != "none"]
    if not changes:
        return tables
    events = _events(tables)
    added = []
    for r in changes:
        week = pd.date_range(pd.Timestamp(r["date"]), periods=7)
        if r["action"] == "remove_promotion":
            events = events[~((events["event_type"] == "promotion") & events["date"].isin(week))]
        elif r["action"] == "add_promotion":
            added += [{"date": d, "event_type": "promotion", "name": "Promotion (confirmed)", "value": float(r["after"])}
                      for d in week]
        elif r["action"] == "add_event":
            added += [{"date": d, "event_type": "one_off", "name": r["after"], "value": 1.0} for d in week]
    if added:
        events = pd.concat([events, pd.DataFrame(added)], ignore_index=True)
    events = events.sort_values(["date", "event_type", "name"]).reset_index(drop=True)
    return {**tables, "marketing_events": events}
