from student_agent.db import get_connection
from student_agent.tools.assessment_breakdown import ASSESSMENTS_QUERY, build_breakdown
from student_agent.tools.attendance_detail import LECTURES_QUERY, build_attendance
from student_agent.tools.course_overview import build_overview
from student_agent.tools.missing_work import find_missing_work
from student_agent.tools.performance_trend import compute_trend
from student_agent.tools.risk_assessment import compute_risk

# The student_id is part of this query: a course that is not the student's loads nothing.
COURSE_QUERY = """
    SELECT c.pass_mark, c.final_max, c.final_exam_date, g.midterm, g.final,
           c.midterm_max,
           (SELECT COALESCE(SUM(a.weight), 0)
            FROM assessments a WHERE a.course_id = c.course_id),
           c.name, uc.enrollment_date
    FROM user_courses uc
    JOIN courses c ON c.course_id = uc.course_id
    LEFT JOIN course_grades g ON g.user_course_id = uc.user_course_id
    WHERE uc.user_course_id = %s AND uc.student_id = %s
"""

COURSE_LIST_QUERY = """
    SELECT uc.user_course_id, c.name, uc.completed
    FROM user_courses uc
    JOIN courses c ON c.course_id = uc.course_id
    WHERE uc.student_id = %s
    ORDER BY c.name
"""


def fetch_course_data(cur, student_id, user_course_id):
    """Read every row we need for one course, using a cursor that is already open.

    Returns None when this course does not belong to this student (or does not exist).
    """
    cur.execute(COURSE_QUERY, (user_course_id, student_id))
    row = cur.fetchone()
    if row is None:
        return None

    cur.execute(ASSESSMENTS_QUERY, (user_course_id,))
    assessment_rows = cur.fetchall()

    cur.execute(LECTURES_QUERY, (user_course_id,))
    lecture_rows = cur.fetchall()

    return {
        "name": row[7],
        "enrollment_date": row[8],
        "course_row": row[:7],
        "assessment_rows": assessment_rows,
        "lecture_rows": lecture_rows,
    }


def load_course_data(student_id, user_course_id):
    """One connection, three queries: everything about one course of one student."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            return fetch_course_data(cur, student_id, user_course_id)
    finally:
        conn.close()


def load_all_courses_data(student_id, include_completed=False):
    """All the student's courses through ONE connection.

    Returns a list of (user_course_id, completed, data).
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(COURSE_LIST_QUERY, (student_id,))
            listed = cur.fetchall()

            loaded = []
            for user_course_id, name, completed in listed:
                if completed and not include_completed:
                    continue
                data = fetch_course_data(cur, student_id, user_course_id)
                if data is not None:
                    loaded.append((user_course_id, bool(completed), data))
            return loaded
    finally:
        conn.close()


def build_course_state(data, today):
    """Run every calculation on rows that are already loaded. No database here."""
    weight_rows = [(r[2], r[3], r[4], r[5]) for r in data["assessment_rows"]]
    overview = build_overview(data["course_row"], weight_rows, today)

    breakdown = build_breakdown(data["assessment_rows"], today)
    trend = compute_trend(breakdown["assessments"])

    if breakdown["status"] == "OK":
        missing = find_missing_work(breakdown["assessments"], today)
    else:
        missing = {"status": breakdown["status"]}

    attendance = build_attendance(data["lecture_rows"], data["enrollment_date"], today)
    risk = compute_risk(overview, trend, attendance, missing)

    return {
        "name": data["name"],
        "overview": overview,
        "breakdown": breakdown,
        "trend": trend,
        "attendance": attendance,
        "missing": missing,
        "risk": risk,
    }