from datetime import date, datetime

from student_agent.tools import course_data

TODAY = date(2026, 11, 1)

# (pass_mark, final_max, exam_date, midterm, final, midterm_max, assessments_weight, name, enrollment_date)
COURSE_ROW = (50, 50, date(2026, 12, 2), 6, None, 15, 35,
              "Data Structures", date(2026, 9, 1))

# (name, type, weight, max_score, due_date, score, submitted_at)
ASSESSMENT_ROWS = [
    ("Quiz 1", "quiz", 5, 10, date(2026, 10, 1), 9, datetime(2026, 10, 1, 9, 0)),
    ("Quiz 2", "quiz", 5, 10, date(2026, 10, 10), 5, datetime(2026, 10, 10, 9, 0)),
    ("Assignment 1", "assignment", 10, 10, date(2026, 10, 15), 7, datetime(2026, 10, 14, 10, 0)),
    ("Assignment 2", "assignment", 10, 10, date(2026, 10, 22), None, None),
    ("Oral", "oral", 5, 5, date(2026, 11, 15), None, None),
]

# (name, date, topic, attended): absent from lectures 3, 7 and 9
LECTURE_ROWS = [
    (f"Lecture {n}", date(2026, 10, n), f"Topic {n}", n not in (3, 7, 9))
    for n in range(1, 11)
]


class FakeCursor:
    """Returns prepared results, one for each execute() call, in order."""

    def __init__(self, results):
        self.results = list(results)
        self.queries = []
        self.current = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.queries.append((query, params))
        self.current = self.results.pop(0)

    def fetchone(self):
        return self.current

    def fetchall(self):
        return self.current


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = False

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True


def use_connection(monkeypatch, conn):
    opened = []

    def fake_connect():
        opened.append(1)
        return conn

    monkeypatch.setattr(course_data, "get_connection", fake_connect)
    return opened


def test_a_course_that_is_not_yours_loads_nothing(monkeypatch):
    cursor = FakeCursor([None])
    conn = FakeConnection(cursor)
    use_connection(monkeypatch, conn)

    assert course_data.load_course_data(student_id=1, user_course_id=99) is None
    assert len(cursor.queries) == 1
    assert cursor.queries[0][1] == (99, 1)
    assert "student_id" in cursor.queries[0][0]
    assert conn.closed is True


def test_everything_loads_through_one_connection(monkeypatch):
    cursor = FakeCursor([COURSE_ROW, ASSESSMENT_ROWS, LECTURE_ROWS])
    conn = FakeConnection(cursor)
    opened = use_connection(monkeypatch, conn)

    data = course_data.load_course_data(student_id=2, user_course_id=5)

    assert len(opened) == 1
    assert len(cursor.queries) == 3
    assert conn.closed is True
    assert data["name"] == "Data Structures"
    assert data["enrollment_date"] == date(2026, 9, 1)
    assert data["course_row"] == COURSE_ROW[:7]
    assert data["assessment_rows"] == ASSESSMENT_ROWS


def test_all_courses_skips_completed_by_default(monkeypatch):
    listing = [(1, "Data Structures", False), (2, "Old Course", True), (3, "Algorithms", None)]
    cursor = FakeCursor([
        listing,
        COURSE_ROW, ASSESSMENT_ROWS, LECTURE_ROWS,   # course 1
        COURSE_ROW, ASSESSMENT_ROWS, LECTURE_ROWS,   # course 3
    ])
    opened = use_connection(monkeypatch, FakeConnection(cursor))

    loaded = course_data.load_all_courses_data(7)

    assert [user_course_id for user_course_id, completed, data in loaded] == [1, 3]
    assert [completed for user_course_id, completed, data in loaded] == [False, False]
    assert len(opened) == 1


def test_all_courses_can_include_completed(monkeypatch):
    cursor = FakeCursor([
        [(2, "Old Course", True)],
        COURSE_ROW, ASSESSMENT_ROWS, LECTURE_ROWS,
    ])
    use_connection(monkeypatch, FakeConnection(cursor))

    loaded = course_data.load_all_courses_data(7, include_completed=True)

    assert len(loaded) == 1
    assert loaded[0][0] == 2
    assert loaded[0][1] is True


def test_state_is_built_from_the_loaded_rows():
    data = {
        "name": "Data Structures",
        "enrollment_date": date(2026, 9, 1),
        "course_row": COURSE_ROW[:7],
        "assessment_rows": ASSESSMENT_ROWS,
        "lecture_rows": LECTURE_ROWS,
    }
    state = course_data.build_course_state(data, TODAY)

    overview = state["overview"]
    assert overview["status"] == "OK"
    assert overview["earned_so_far"] == 20.0       # 4.5 + 2.5 + 7.0 + midterm 6
    assert overview["required_in_final"] == 30.0   # max(50 - 20, 20)
    assert overview["required_pct_of_final"] == 60.0
    assert overview["binding_rule"] == "TOTAL"
    assert overview["pending_assessments_weight"] == 5.0
    assert overview["coursework_max"] == 50.0
    assert overview["course_total_ok"] is True
    assert overview["days_to_final"] == 31

    assert state["breakdown"]["biggest_loss_type"] == "assignment"
    assert state["trend"]["direction"] == "DOWN"
    assert state["trend"]["biggest_drop"]["change"] == -40.0
    assert state["attendance"]["attendance_pct"] == 70.0
    assert state["missing"]["missing_points_lost"] == 10.0

    risk = state["risk"]
    assert risk["risk_level"] == "MEDIUM"
    assert {e["code"] for e in risk["evidence"]} == {
        "HIGH_FINAL_REQUIREMENT", "TREND_DOWN", "LOW_ATTENDANCE", "MISSING_WORK",
    }
    assert risk["data_gaps"] == []


def test_state_with_no_assessments_and_no_lectures():
    data = {
        "name": "Empty Course",
        "enrollment_date": None,
        "course_row": (50, 50, date(2026, 12, 2), 10, None, 15, 0),
        "assessment_rows": [],
        "lecture_rows": [],
    }
    state = course_data.build_course_state(data, TODAY)

    assert state["breakdown"]["status"] == "NO_ASSESSMENTS"
    assert state["trend"]["status"] == "INSUFFICIENT_DATA"
    assert state["attendance"]["status"] == "NO_LECTURES_HELD"
    assert state["missing"] == {"status": "NO_ASSESSMENTS"}
    assert state["overview"]["required_in_final"] == 40.0   # 50 - 10
    assert state["risk"]["risk_level"] == "HIGH"            # 80% of the final is required
    assert set(state["risk"]["data_gaps"]) == {
        "COURSE_TOTAL_MISMATCH", "NOT_ENOUGH_GRADES_FOR_TREND", "NO_ATTENDANCE_DATA",
    }