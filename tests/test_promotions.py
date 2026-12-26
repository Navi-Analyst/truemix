"""Roadmap 3d, "was this a promotion?" (src/data_ops/promotions.py): weeks that look like an unrecorded sale, or a
recorded sale with no sales jump, become questions; the answers are saved like fix decisions and change the
promotions data the models get. Runs on a copy of the demo client."""

import contextlib
import io

import pandas as pd
import pytest

import src.core.paths as paths
from src.core.tables import data_version, load_table, save_table
from src.data_ops import promotions
from src.data_ops.fixes import apply_all_fixes, load_rules, read_log
from src.data_ops.load_data import load_client
from src.data_ops.pipeline import publish

# Two sale weeks of the demo that a deleted calendar entry turns into an unrecorded sale (each a clear jump).
DELETED = ["2025-08-18", "2025-10-06"]


def _delete_sales(client, weeks):
    """Remove these weeks' rows from the client's promotions export (as if the person forgot to log them)."""
    path = paths.client_paths(client)["data"] / "promotions_export.csv"
    promos = pd.read_csv(path)
    days = pd.to_datetime(promos["Date"])
    gone = pd.Series(False, index=promos.index)
    for w in weeks:
        gone |= (days >= pd.Timestamp(w)) & (days < pd.Timestamp(w) + pd.Timedelta(days=7))
    path.write_bytes(promos[~gone].to_csv(index=False, lineterminator="\n").encode())


def _quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a)


def test_the_demo_has_nothing_to_ask(demo_copy):
    """Its promotions file is complete: every sales jump has its sale, every sale its jump."""
    waiting, not_sure = promotions.open_questions(demo_copy)
    assert waiting == [] and not_sure == []


def test_a_forgotten_sale_is_asked_about(demo_copy):
    _delete_sales(demo_copy, DELETED)
    waiting, _ = promotions.open_questions(demo_copy)
    jumps = [q for q in waiting if q["kind"] == "sales_jump"]
    assert sorted(f"{q['week']:%Y-%m-%d}" for q in jumps) == DELETED
    q = jumps[0]
    assert "no promotion is recorded" in q["question"] and "Was there a sale or discount?" in q["question"]
    assert [c for c, _ in q["choices"]] == ["promotion", "event", "no", "not_sure"]     # never a plain "ignore"


def test_confirming_the_sale_adds_it_to_the_promotions(demo_copy):
    _delete_sales(demo_copy, DELETED)
    q = promotions.open_questions(demo_copy)[0][0]
    promotions.save_answer(demo_copy, q, "promotion", 20, "Summer sale")
    rule = load_rules(demo_copy)[-1]
    assert rule["check"] == promotions.CHECK and rule["action"] == "add_promotion" and rule["after"] == 20
    assert "Summer sale" in rule["reason"] and rule["decided_by"] == "person"
    assert read_log(demo_copy)["id"].iloc[-1] == q["id"]                       # in the change log too

    events = apply_all_fixes(load_client(demo_copy)[0], load_rules(demo_copy))["marketing_events"]
    week = events[(events["date"] >= q["week"]) & (events["date"] < q["week"] + pd.Timedelta(days=7))]
    assert len(week) == 7 and (week["value"] == 20).all() and (week["event_type"] == "promotion").all()
    left = [x["id"] for x in promotions.open_questions(demo_copy)[0]]
    assert q["id"] not in left and len(left) == len(DELETED) - 1                # answered: not asked again


def test_a_promotion_without_a_discount_uses_the_usual_one(demo_copy):
    _delete_sales(demo_copy, DELETED[:1])
    q = promotions.open_questions(demo_copy)[0][0]
    promotions.save_answer(demo_copy, q, "promotion")
    rule = load_rules(demo_copy)[-1]
    assert rule["after"] == 22.0 and "usual sale discount (22%)" in rule["reason"]   # the demo's median sale day


def test_something_else_becomes_a_one_off_event(demo_copy):
    _delete_sales(demo_copy, DELETED[:1])
    q = promotions.open_questions(demo_copy)[0][0]
    promotions.save_answer(demo_copy, q, "event", note="TV feature")
    events = apply_all_fixes(load_client(demo_copy)[0], load_rules(demo_copy))["marketing_events"]
    one_off = events[events["event_type"] == "one_off"]
    assert len(one_off) == 7 and (one_off["name"] == "week_20250818").all()
    assert promotions.open_questions(demo_copy)[0] == []


def test_no_and_not_sure_change_nothing_but_are_remembered(demo_copy):
    _delete_sales(demo_copy, DELETED)
    before = apply_all_fixes(load_client(demo_copy)[0], load_rules(demo_copy))["marketing_events"]
    first, second = promotions.open_questions(demo_copy)[0][:2]
    promotions.save_answer(demo_copy, first, "no")
    promotions.save_answer(demo_copy, second, "not_sure")
    after = apply_all_fixes(load_client(demo_copy)[0], load_rules(demo_copy))["marketing_events"]
    pd.testing.assert_frame_equal(before.reset_index(drop=True), after.reset_index(drop=True))
    waiting, not_sure = promotions.open_questions(demo_copy)
    assert waiting == [] and [r["id"] for r in not_sure] == [second["id"]]


def test_a_sale_that_didnt_run_is_asked_about_and_can_be_taken_out(demo_copy):
    """Add a made-up sale in an ordinary week: the sales didn't move, so TrueMix asks whether it really ran."""
    path = paths.client_paths(demo_copy)["data"] / "promotions_export.csv"
    extra = "".join(f"{d:%Y-%m-%d},Made-up sale,30\n" for d in pd.date_range("2025-03-03", periods=7))
    path.write_bytes(path.read_bytes() + extra.encode())
    q = next(q for q in promotions.open_questions(demo_copy)[0] if q["kind"] == "sale_no_jump")
    assert f"{q['week']:%Y-%m-%d}" == "2025-03-03" and "Did the sale run as recorded?" in q["question"]
    assert [c for c, _ in q["choices"]] == ["ran", "didnt_run", "not_sure"]
    promotions.save_answer(demo_copy, q, "didnt_run")
    events = apply_all_fixes(load_client(demo_copy)[0], load_rules(demo_copy))["marketing_events"]
    assert not (events["name"] == "Made-up sale").any()


def test_holiday_weeks_are_not_asked_about(demo_copy):
    """Black Friday week without its sale: the models already allow for the holiday, so no question."""
    _delete_sales(demo_copy, ["2025-11-24"])
    assert not [q for q in promotions.open_questions(demo_copy)[0] if f"{q['week']:%Y-%m-%d}" == "2025-11-24"]


def test_weeks_no_model_explains_become_questions(demo_copy):
    save_table(pd.DataFrame({"target": ["revenue", "revenue"], "week": ["2025-05-05", "2025-06-02"],
                             "miss": [0.4, -0.3]}), demo_copy, "unexplained_weeks")
    waiting = promotions.open_questions(demo_copy)[0]
    kinds = {f"{q['week']:%Y-%m-%d}": q for q in waiting}
    assert kinds["2025-05-05"]["kind"] == "unexplained_up" and "what every model expects" in kinds["2025-05-05"]["question"]
    down = kinds["2025-06-02"]
    assert down["kind"] == "unexplained_down" and [c for c, _ in down["choices"]] == ["event", "no", "not_sure"]


def test_at_most_five_questions_the_biggest_shown_by_date(demo_copy):
    weeks = pd.date_range("2025-03-03", periods=8, freq="7D")
    save_table(pd.DataFrame({"target": "revenue", "week": weeks.strftime("%Y-%m-%d"),
                             "miss": [0.2, 0.9, 0.3, 0.5, 0.25, 0.6, 0.4, 0.35]}), demo_copy, "unexplained_weeks")
    waiting = promotions.open_questions(demo_copy)[0]
    assert len(waiting) == promotions.MAX_QUESTIONS
    changes = sorted(round(q["change"], 2) for q in waiting)
    assert changes == [0.3, 0.35, 0.4, 0.5, 0.9]                 # the five biggest (0.6 skipped, see below)...
    assert [q["week"] for q in waiting] == sorted(q["week"] for q in waiting)          # ...shown by date
    assert 0.6 not in changes          # the week of 7 Apr 2025 had a recorded sale: that explains it, so no question


def test_publishing_saves_the_questions_and_readiness_warns(demo_copy):
    from src.measurement.readiness import gate
    _delete_sales(demo_copy, DELETED)
    published, _ = _quiet(publish, demo_copy)
    assert published
    table = load_table(demo_copy, "promotion_questions")
    assert sorted(pd.to_datetime(table["week"]).dt.strftime("%Y-%m-%d")) == DELETED
    assert (table["status"] == "waiting").all()
    row = gate(demo_copy, "revenue", save=False).set_index("check").loc["Promotions to confirm"]
    assert row["status"] == "warn" and "week of 18 Aug 2025: waiting" in row["example"]


def test_answers_change_the_data_version_only_when_they_change_the_data(demo_copy):
    _delete_sales(demo_copy, DELETED)
    _quiet(publish, demo_copy)
    start = data_version(demo_copy)
    first, second = promotions.open_questions(demo_copy)[0][:2]
    promotions.save_answer(demo_copy, first, "no")
    _quiet(publish, demo_copy)
    assert data_version(demo_copy) == start                         # "no" changes nothing the models see
    promotions.save_answer(demo_copy, second, "promotion", 20)
    _quiet(publish, demo_copy)
    assert data_version(demo_copy) != start                         # a confirmed sale does: the models re-run
    with pytest.raises(FileNotFoundError):
        load_table(demo_copy, "promotion_questions")                # nothing left to ask: the table goes


def test_a_wrong_answer_or_discount_is_refused(demo_copy):
    _delete_sales(demo_copy, DELETED[:1])
    q = promotions.open_questions(demo_copy)[0][0]
    with pytest.raises(ValueError):
        promotions.save_answer(demo_copy, q, "ignore")
    with pytest.raises(ValueError):
        promotions.save_answer(demo_copy, q, "promotion", 150)


def test_run_page_asks_and_saves_the_answer(demo_copy, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from src.app import style
    _delete_sales(demo_copy, DELETED)
    monkeypatch.setattr(style, "local_mode", lambda: True)
    at = AppTest.from_string("from src.app import style\nstyle.inject_css()\n"
                             f"st = __import__('streamlit')\nst.session_state['client'] = {demo_copy!r}\n"
                             "from src.app.run import page\npage()", default_timeout=120).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "2 week(s)** to confirm" in text and "no promotion is recorded" in text
    at.number_input(key="promo_discount_0").set_value(20.0).run()
    at.button(key="promo_promotion_0").click().run()
    rule = load_rules(demo_copy)[-1]
    assert rule["action"] == "add_promotion" and rule["after"] == 20.0 and rule["decided_by"] == "person"
    assert "1 week(s)** to confirm" in " ".join(m.value for m in at.markdown)


def test_the_trust_check_saves_the_weeks_no_model_explains(demo_copy):
    from src.measurement import regression
    from src.measurement.trust import run
    regression.fit(demo_copy, "revenue")
    save_table(pd.DataFrame({"target": ["revenue", "transactions"], "week": ["2020-01-06", "2020-01-06"],
                             "miss": [0.5, 0.5]}), demo_copy, "unexplained_weeks")
    run(demo_copy, "revenue", say=lambda *a: None)
    saved = load_table(demo_copy, "unexplained_weeks")
    assert "2020-01-06" not in saved.loc[saved["target"] == "revenue", "week"].astype(str).tolist()   # replaced
    assert saved.loc[saved["target"] == "transactions", "week"].astype(str).tolist() == ["2020-01-06"]  # kept
