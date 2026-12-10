from datetime import date

import psycopg2

from student_agent.tools.assessment_breakdown import get_assessment_breakdown
from student_agent.tools.attendance_detail import get_attendance_detail
from student_agent.tools.course_data import build_course_state, load_course_data
from student_agent.tools.course_overview import get_course_overview
from student_agent.tools.missing_work import get_missing_work
from student_agent.tools.performance_trend import get_performance_trend
from student_agent.tools.risk_assessment import get_risk_assessment
from student_agent.tools.student_courses import list_student_courses

# Count every database connection that gets opened.
connections = {"count": 0}
real_connect = psycopg2.connect


def counting_connect(*args, **kwargs):
    connections["count"] += 1
    return real_connect(*args, **kwargs)


psycopg2.connect = counting_connect

TODAY = date.today()
mismatches = 0
sample = None

for student_id in range(1, 6):
    for course in list_student_courses(student_id)["courses"]:
        uc = course["user_course_id"]
        sample = sample or (student_id, uc)

        old = {
            "overview": get_course_overview(uc, TODAY),
            "breakdown": get_assessment_breakdown(uc, TODAY),
            "trend": get_performance_trend(uc, TODAY),
            "attendance": get_attendance_detail(uc, TODAY),
            "missing": get_missing_work(uc, TODAY),
            "risk": get_risk_assessment(uc, TODAY),
        }
        new = build_course_state(load_course_data(student_id, uc), TODAY)

        for key, value in old.items():
            if value != new[key]:
                mismatches += 1
                print("MISMATCH:", "student", student_id, "course", uc, key)

print("mismatches:", mismatches)

student_id, uc = sample
before = connections["count"]
get_course_overview(uc, TODAY)
get_risk_assessment(uc, TODAY)
print("old way (overview + risk):", connections["count"] - before, "connections")

before = connections["count"]
load_course_data(student_id, uc)
print("new way (everything):", connections["count"] - before, "connection")

print("someone else's course:", load_course_data(student_id, uc + 1000))