from datetime import date, datetime

from student_agent.tools.course_data import build_course_state
from student_agent.tools.views import (
    compact, days_ar, describe_item, make_courses_overview, make_details,
    make_snapshot, make_study_plan, make_study_plan_text, marks_ar,
)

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


def data_of(course_row=COURSE_ROW, assessments=ASSESSMENT_ROWS,
            lectures=LECTURE_ROWS, name="Data Structures"):
    return {
        "name": name,
        "enrollment_date": date(2026, 9, 1),
        "course_row": course_row,
        "assessment_rows": assessments,
        "lecture_rows": lectures,
    }


def state_of(**changes):
    return build_course_state(data_of(**changes), TODAY)


def test_compact_drops_empty_values_but_keeps_zero_and_false():
    value = {"a": None, "b": [], "c": {}, "d": 0, "e": False,
             "f": {"g": None}, "h": [{"i": None, "j": 1}]}
    assert compact(value) == {"d": 0, "e": False, "h": [{"j": 1}]}


def test_snapshot_has_the_whole_picture():
    s = make_snapshot(state_of())

    assert s["course"] == "Data Structures"
    assert s["position"] == {
        "status": "OK", "earned_so_far": 20.0, "coursework_max": 50.0,
        "required_in_final": 30.0, "required_pct_of_final": 60.0,
        "final_max": 50.0, "final_min": 20, "binding_rule": "TOTAL",
        "pass_still_possible": True, "pending_assessments_weight": 5.0,
        "days_to_final": 31,
    }
    assert s["risk"]["level"] == "MEDIUM"
    assert {e["code"] for e in s["risk"]["evidence"]} == {
        "HIGH_FINAL_REQUIREMENT", "TREND_DOWN", "LOW_ATTENDANCE", "MISSING_WORK",
    }
    assert s["attendance"]["attendance_pct"] == 70.0
    assert s["attendance"]["absent"] == 3
    assert s["attendance"]["recent_pct"] == 50.0
    assert s["trend"]["direction"] == "DOWN"
    assert s["trend"]["biggest_drop"]["change"] == -40.0
    assert s["work"]["missing"] == ["Assignment 2"]
    assert s["work"]["missing_points_lost"] == 10.0
    assert s["work"]["upcoming"] == [{"name": "Oral", "days_left": 14}]


def test_snapshot_leaves_the_heavy_lists_for_the_details():
    s = make_snapshot(state_of())
    assert "series" not in s["trend"]
    assert "absences" not in s["attendance"]
    assert "data_gaps" not in s["risk"]
    assert "range" not in s["risk"]


def test_details_assessments():
    d = make_details(state_of(), "assessments")
    assert [a["name"] for a in d["assessments"]] == [
        "Quiz 1", "Quiz 2", "Assignment 1", "Assignment 2", "Oral",
    ]
    assert d["assessments"][0] == {
        "name": "Quiz 1", "type": "quiz", "status": "GRADED",
        "score": 9.0, "pct": 90.0, "weight": 5.0, "points_lost": 0.5,
    }
    assert d["assessments"][4] == {
        "name": "Oral", "type": "oral", "status": "PENDING", "weight": 5.0,
    }
    assert d["biggest_loss_type"] == "assignment"
    assert "quiz" in d["by_type"]


def test_details_attendance():
    d = make_details(state_of(), "attendance")
    assert len(d["absences"]) == 3
    assert d["absences"][0] == {"name": "Lecture 3", "date": "2026-10-03", "topic": "Topic 3"}


def test_details_trend():
    d = make_details(state_of(), "trend")
    assert len(d["series"]) == 3


def test_details_missing():
    d = make_details(state_of(), "missing")
    assert d["missing"][0]["name"] == "Assignment 2"


def test_details_unknown_section():
    d = make_details(state_of(), "nonsense")
    assert d["status"] == "UNKNOWN_SECTION"
    assert "trend" in d["allowed"]


def test_courses_overview_puts_the_urgent_course_first():
    empty = data_of(
        course_row=(50, 50, date(2026, 12, 2), 10, None, 15, 0),
        assessments=[], lectures=[], name="Empty Course",
    )
    loaded = [(1, False, data_of()), (2, False, empty),
              (3, True, data_of(name="Old Course"))]
    result = make_courses_overview(loaded, TODAY)

    courses = result["courses"]
    assert [c["user_course_id"] for c in courses] == [2, 1, 3]
    assert courses[0]["risk"] == "HIGH"
    assert courses[0]["main_reason"] == "HIGH_FINAL_REQUIREMENT"
    assert set(courses[0]["gaps"]) == {
        "COURSE_TOTAL_MISMATCH", "NOT_ENOUGH_GRADES_FOR_TREND", "NO_ATTENDANCE_DATA",
    }
    assert courses[1] == {
        "user_course_id": 1, "course": "Data Structures", "risk": "MEDIUM",
        "main_reason": "HIGH_FINAL_REQUIREMENT", "days_to_final": 31,
    }
    assert "completed" not in courses[0]
    assert courses[2]["completed"] is True


def test_courses_overview_with_no_courses():
    assert make_courses_overview([], TODAY) == {"status": "NO_COURSES"}


def test_plan_spreads_the_items_over_the_weeks():
    plan = make_study_plan(state_of())

    assert plan["status"] == "OK"
    assert plan["days_to_final"] == 31
    assert plan["risk"] == "MEDIUM"
    assert plan["required_in_final"] == 30.0
    assert [w["week"] for w in plan["weeks"]] == [1, 2, 3, 4]
    kinds = [[i["kind"] for i in w["items"]] for w in plan["weeks"]]
    assert kinds == [
        ["missing_work", "missed_lecture"],
        ["missed_lecture", "missed_lecture", "upcoming_work"],
        ["weak_type"],
        ["review"],
    ]


def test_plan_items_are_short_lines_with_their_source():
    weeks = make_study_plan(state_of())["weeks"]

    assert weeks[0]["items"][0] == {
        "kind": "missing_work",
        "line": "Assignment 2 (assignment) was not submitted: 10 marks lost, 10 days overdue",
    }
    assert weeks[0]["items"][1] == {
        "kind": "missed_lecture",
        "line": "Missed Lecture 3 on 2026-10-03: topic Topic 3",
    }
    assert weeks[1]["items"][2] == {
        "kind": "upcoming_work",
        "line": "Oral (oral) is due in 14 days, worth 5 marks",
    }
    assert weeks[2]["items"][0] == {
        "kind": "weak_type",
        "line": "assignment work lost the most marks and has the lowest percentage: "
                "13 marks lost, 35% performance",
    }
    assert weeks[3]["items"] == [
        {"kind": "review", "line": "Review the items of the earlier weeks"}
    ]


def test_describe_item_variants():
    assert describe_item({"kind": "missed_lecture", "lecture": "Lecture 3",
                          "date": "2026-10-03", "topic": None}) == "Missed Lecture 3 on 2026-10-03"
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 5.0, "due_in_days": 1}) == "Quiz (quiz) is due in 1 day, worth 5 marks"
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 5.0, "due_in_days": 0}) == "Quiz (quiz) is due today, worth 5 marks"
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 2.5, "due_in_days": None}) == "Quiz (quiz) has no due date, worth 2.5 marks"
    assert describe_item({"kind": "weak_type", "type": "project", "points_lost": 3.0,
                          "performance_pct": 40.0, "measure": ["lowest_percentage"]}) == (
        "project work has the lowest percentage: 3 marks lost, 40% performance")


def test_plan_items_carry_only_a_kind_and_a_line():
    for week in make_study_plan(state_of())["weeks"]:
        for item in week["items"]:
            assert set(item) == {"kind", "line"}
            
def test_plan_with_few_days_left_is_one_block():
    row = (50, 50, date(2026, 11, 4), 6, None, 15, 35)
    plan = make_study_plan(state_of(course_row=row))
    assert plan["days_to_final"] == 3
    assert len(plan["weeks"]) == 1
    assert len(plan["weeks"][0]["items"]) == 6


def test_plan_is_capped_at_six_weeks():
    row = (50, 50, date(2027, 5, 1), 6, None, 15, 35)
    plan = make_study_plan(state_of(course_row=row))
    assert plan["days_to_final"] == 181
    assert len(plan["weeks"]) == 6


def test_plan_without_an_exam_date():
    row = (50, 50, None, 6, None, 15, 35)
    assert make_study_plan(state_of(course_row=row)) == {"status": "NO_EXAM_DATE"}


def test_plan_after_the_exam_date():
    row = (50, 50, date(2026, 10, 1), 6, None, 15, 35)
    assert make_study_plan(state_of(course_row=row)) == {"status": "EXAM_DATE_PASSED"}


def test_plan_with_nothing_to_fix():
    perfect = [("Quiz 1", "quiz", 5, 10, date(2026, 10, 1), 10, datetime(2026, 10, 1, 9, 0))]
    plan = make_study_plan(state_of(
        course_row=(50, 50, date(2026, 12, 2), 15, None, 15, 5),
        assessments=perfect, lectures=[],
    ))
    assert plan["status"] == "NO_ITEMS"
    assert "weeks" not in plan
    assert plan["days_to_final"] == 31

def test_snapshot_says_where_the_most_points_were_lost():
    s = make_snapshot(state_of())
    assert s["most_points_lost_in"] == {
        "type": "assignment", "points_lost": 13.0, "performance_pct": 35.0,
    }    

PLAN_EN = (
    "Week 1: Assignment 2 (assignment) was not submitted: 10 marks lost, 10 days overdue; "
    "Missed Lecture 3 on 2026-10-03: topic Topic 3\n"
    "Week 2: Missed Lecture 7 on 2026-10-07: topic Topic 7; "
    "Missed Lecture 9 on 2026-10-09: topic Topic 9; "
    "Oral (oral) is due in 14 days, worth 5 marks\n"
    "Week 3: assignment work lost the most marks and has the lowest percentage: "
    "13 marks lost, 35% performance\n"
    "Week 4: Review the items of the earlier weeks"
)

PLAN_AR = (
    "الأسبوع 1: Assignment 2 (واجب) ما اتسلّمش وضاع فيه 10 درجات، ومتأخر 10 أيام؛ "
    "مراجعة Lecture 3 (فاتتك بتاريخ 2026-10-03)، موضوعها: Topic 3\n"
    "الأسبوع 2: مراجعة Lecture 7 (فاتتك بتاريخ 2026-10-07)، موضوعها: Topic 7؛ "
    "مراجعة Lecture 9 (فاتتك بتاريخ 2026-10-09)، موضوعها: Topic 9؛ "
    "Oral (شفوي) ميعاده بعد 14 يوم، ووزنه 5 درجات\n"
    "الأسبوع 3: الواجبات: أكتر نوع ضاعت منه درجات وأقل نوع في نسبة الأداء، "
    "ضاع 13 درجة ونسبة الأداء 35%\n"
    "الأسبوع 4: مراجعة اللي فات"
)


def test_plan_text_in_english():
    r = make_study_plan_text(state_of())
    assert r["status"] == "OK"
    assert r["course"] == "Data Structures"
    assert r["days_to_final"] == 31
    assert r["weeks"] == 4
    assert r["plan_text"] == PLAN_EN


def test_plan_text_in_arabic():
    assert make_study_plan_text(state_of(), "ar")["plan_text"] == PLAN_AR


def test_plan_text_passes_the_other_statuses_through():
    row = (50, 50, None, 6, None, 15, 35)
    assert make_study_plan_text(state_of(course_row=row)) == {"status": "NO_EXAM_DATE"}


def test_arabic_wording():
    assert describe_item({"kind": "missed_lecture", "lecture": "Lecture 3",
                          "date": "2026-10-03", "topic": None}, "ar") == (
        "مراجعة Lecture 3 (فاتتك بتاريخ 2026-10-03)")
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 2.0, "due_in_days": 2}, "ar") == (
        "Quiz (كويز) ميعاده بعد يومين، ووزنه درجتين")
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 2.5, "due_in_days": 0}, "ar") == (
        "Quiz (كويز) ميعاده النهارده، ووزنه 2.5 درجة")
    assert describe_item({"kind": "upcoming_work", "name": "Quiz", "type": "quiz",
                          "weight": 15.0, "due_in_days": None}, "ar") == (
        "Quiz (كويز) مالوش ميعاد محدد، ووزنه 15 درجة")
    assert describe_item({"kind": "missing_work", "name": "Lab", "type": "practical",
                          "points_lost": 0.5, "days_overdue": 0}, "ar") == (
        "Lab (عملي) ما اتسلّمش وضاع فيه 0.5 درجة")
    assert describe_item({"kind": "weak_type", "type": "project", "points_lost": 3.0,
                          "performance_pct": 40.0, "measure": ["lowest_percentage"]}, "ar") == (
        "المشروع: أقل نوع في نسبة الأداء، ضاع 3 درجات ونسبة الأداء 40%")


def test_arabic_counts():
    assert [days_ar(n) for n in (1, 2, 5, 10, 11, 14)] == [
        "يوم واحد", "يومين", "5 أيام", "10 أيام", "11 يوم", "14 يوم"]
    assert [marks_ar(v) for v in (1, 2, 5.0, 2.5, 13.0, 0.5)] == [
        "درجة واحدة", "درجتين", "5 درجات", "2.5 درجة", "13 درجة", "0.5 درجة"]    