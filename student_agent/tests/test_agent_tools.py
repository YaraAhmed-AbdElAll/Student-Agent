from datetime import date, datetime

import pytest

from student_agent.tools import agent_tools as at

TODAY = date(2026, 11, 1)

COURSE_ROW = (50, 50, date(2026, 12, 2), 6, None, 15, 35)
ASSESSMENT_ROWS = [
    ("Quiz 1", "quiz", 5, 10, date(2026, 10, 1), 9, datetime(2026, 10, 1, 9, 0)),
    ("Quiz 2", "quiz", 5, 10, date(2026, 10, 10), 5, datetime(2026, 10, 10, 9, 0)),
    ("Assignment 1", "assignment", 10, 10, date(2026, 10, 15), 7, datetime(2026, 10, 14, 10, 0)),
    ("Assignment 2", "assignment", 10, 10, date(2026, 10, 22), None, None),
    ("Oral", "oral", 5, 5, date(2026, 11, 15), None, None),
]
LECTURE_ROWS = [
    (f"Lecture {n}", date(2026, 10, n), f"Topic {n}", n not in (3, 7, 9))
    for n in range(1, 11)
]

LOGGED_IN = {"configurable": {"student_id": 9}}
NOT_LOGGED_IN = {"configurable": {}}

COURSE_TOOLS = [
    (at.course_snapshot_tool, {"user_course_id": 5}),
    (at.course_details_tool, {"user_course_id": 5, "section": "trend"}),
    (at.simulate_tool, {"user_course_id": 5, "hypothetical_final": 30}),
    (at.study_plan_tool, {"user_course_id": 5}),
]
IDS = ["snapshot", "details", "simulate", "plan"]


def main_data():
    return {
        "name": "Data Structures",
        "enrollment_date": date(2026, 9, 1),
        "course_row": COURSE_ROW,
        "assessment_rows": ASSESSMENT_ROWS,
        "lecture_rows": LECTURE_ROWS,
    }


def must_not_run(*args, **kwargs):
    raise AssertionError("this must not run")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(at, "_today", lambda: TODAY)


@pytest.fixture
def owned(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())


def test_exactly_five_tools():
    assert {t.name for t in at.AGENT_TOOLS} == {
        "get_my_courses_overview", "get_course_snapshot", "get_course_details",
        "simulate_final_score", "get_study_plan_outline",
    }
    assert len(at.AGENT_TOOLS) == 5


def test_the_model_never_sees_student_id_or_config():
    for t in at.AGENT_TOOLS:
        assert "student_id" not in t.args
        assert "config" not in t.args


def test_the_model_only_sends_what_it_should():
    sent = {t.name: set(t.args) for t in at.AGENT_TOOLS}
    assert sent == {
        "get_my_courses_overview": {"include_completed"},
        "get_course_snapshot": {"user_course_id"},
        "get_course_details": {"user_course_id", "section"},
        "simulate_final_score": {"user_course_id", "hypothetical_final"},
        "get_study_plan_outline": {"user_course_id"},
    }


def test_every_tool_has_a_real_description():
    for t in at.AGENT_TOOLS:
        assert len(t.description) > 100


@pytest.mark.parametrize("tool, args", COURSE_TOOLS, ids=IDS)
def test_no_login_is_blocked(monkeypatch, tool, args):
    monkeypatch.setattr(at, "load_course_data", must_not_run)
    assert tool.invoke(args, config=NOT_LOGGED_IN) == {"status": "NOT_LOGGED_IN"}


@pytest.mark.parametrize("tool, args", COURSE_TOOLS, ids=IDS)
def test_someone_elses_course_is_blocked(monkeypatch, tool, args):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: None)
    assert tool.invoke(args, config=LOGGED_IN) == {"status": "NOT_YOURS"}


def test_my_courses_needs_login(monkeypatch):
    monkeypatch.setattr(at, "load_all_courses_data", must_not_run)
    result = at.my_courses_overview_tool.invoke({}, config=NOT_LOGGED_IN)
    assert result == {"status": "NOT_LOGGED_IN"}


def test_student_comes_from_the_config_and_course_from_the_model(monkeypatch):
    seen = {}

    def fake_load(student_id, user_course_id):
        seen["pair"] = (student_id, user_course_id)
        return main_data()

    monkeypatch.setattr(at, "load_course_data", fake_load)
    at.course_snapshot_tool.invoke({"user_course_id": 5}, config=LOGGED_IN)
    assert seen["pair"] == (9, 5)


def test_snapshot_tool(owned):
    r = at.course_snapshot_tool.invoke({"user_course_id": 5}, config=LOGGED_IN)
    assert r["course"] == "Data Structures"
    assert r["position"]["required_in_final"] == 30.0
    assert r["risk"]["level"] == "MEDIUM"


def test_details_tool(owned):
    r = at.course_details_tool.invoke(
        {"user_course_id": 5, "section": "attendance"}, config=LOGGED_IN
    )
    assert len(r["absences"]) == 3


def test_simulation_tool_pass(owned):
    r = at.simulate_tool.invoke(
        {"user_course_id": 5, "hypothetical_final": 40}, config=LOGGED_IN
    )
    assert r["outcome"] == "PASS_GUARANTEED"
    assert r["margin_over_pass"] == 10.0
    assert "failed_rule" not in r


def test_simulation_tool_rejects_a_bad_mark(owned):
    r = at.simulate_tool.invoke(
        {"user_course_id": 5, "hypothetical_final": 60}, config=LOGGED_IN
    )
    assert r == {"status": "INVALID_INPUT", "allowed_min": 0, "allowed_max": 50.0}


def test_study_plan_tool(owned):
    r = at.study_plan_tool.invoke({"user_course_id": 5}, config=LOGGED_IN)
    assert r["status"] == "OK"
    assert r["weeks"] == 4
    assert r["plan_text"].startswith("Week 1: ")


def test_study_plan_tool_in_arabic(owned):
    config = {"configurable": {"student_id": 9, "language": "ar"}}
    r = at.study_plan_tool.invoke({"user_course_id": 5}, config=config)
    assert r["plan_text"].startswith("الأسبوع 1: ")

def test_my_courses_tool_and_the_completed_flag(monkeypatch):
    seen = {}

    def fake_load_all(student_id, include_completed=False):
        seen["args"] = (student_id, include_completed)
        return [(1, False, main_data())]

    monkeypatch.setattr(at, "load_all_courses_data", fake_load_all)

    r = at.my_courses_overview_tool.invoke({}, config=LOGGED_IN)
    assert seen["args"] == (9, False)
    assert r["courses"][0]["course"] == "Data Structures"

    at.my_courses_overview_tool.invoke({"include_completed": True}, config=LOGGED_IN)
    assert seen["args"] == (9, True)