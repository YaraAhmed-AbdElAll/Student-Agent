import json
from datetime import date

import psycopg2

from student_agent.tools.assessment_breakdown import get_assessment_breakdown
from student_agent.tools.attendance_detail import get_attendance_detail
from student_agent.tools.course_data import build_course_state, load_course_data
from student_agent.tools.course_overview import get_course_overview
from student_agent.tools.missing_work import get_missing_work
from student_agent.tools.risk_assessment import get_risk_assessment
from student_agent.tools.student_courses import list_student_courses
from student_agent.tools.views import make_snapshot, make_study_plan

connections = {"count": 0}
real_connect = psycopg2.connect


def counting_connect(*args, **kwargs):
    connections["count"] += 1
    return real_connect(*args, **kwargs)


psycopg2.connect = counting_connect

TODAY = date.today()


def size(value):
    return len(json.dumps(value, default=str, ensure_ascii=False))


for student_id in range(1, 6):
    for course in list_student_courses(student_id)["courses"]:
        uc = course["user_course_id"]

        old_general = size([get_course_overview(uc, TODAY), get_risk_assessment(uc, TODAY)])
        old_plan = size([
            get_course_overview(uc, TODAY), get_attendance_detail(uc, TODAY),
            get_missing_work(uc, TODAY), get_assessment_breakdown(uc, TODAY),
        ])

        before = connections["count"]
        state = build_course_state(load_course_data(student_id, uc), TODAY)
        opened = connections["count"] - before

        snapshot = make_snapshot(state)
        plan = make_study_plan(state)
        print(f"student {student_id} course {uc}: general {old_general} -> {size(snapshot)}"
              f" | plan {old_plan} -> {size(plan)} | connections {opened}")

        if student_id == 2:
            print(json.dumps(snapshot, ensure_ascii=False))
            print(json.dumps(plan, ensure_ascii=False))