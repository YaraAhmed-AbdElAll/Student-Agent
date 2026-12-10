from datetime import date
from typing import Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from student_agent.access import get_language, get_student_id

from student_agent.tools.course_data import (
    build_course_state,
    load_all_courses_data,
    load_course_data,
)
from student_agent.tools.final_simulation import compute_simulation
from student_agent.tools.views import (
    compact,
    make_courses_overview,
    make_details,
    make_snapshot,
    make_study_plan_text,
)


def _today():
    return date.today()


def _course_state(config, user_course_id):
    """Load one course of the logged-in student. Returns (state, error)."""
    student_id = get_student_id(config)
    if student_id is None:
        return None, {"status": "NOT_LOGGED_IN"}
    data = load_course_data(student_id, user_course_id)
    if data is None:
        return None, {"status": "NOT_YOURS"}
    return build_course_state(data, _today()), None


@tool("get_my_courses_overview")
def my_courses_overview_tool(config: RunnableConfig, include_completed: bool = False) -> dict:
    """All the student's courses at a glance, most urgent first: user_course_id, risk level, main reason, days to the final, data gaps. Only for comparing courses (which to focus on) or, with include_completed true, reaching finished courses."""
    student_id = get_student_id(config)
    if student_id is None:
        return {"status": "NOT_LOGGED_IN"}
    loaded = load_all_courses_data(student_id, include_completed)
    return make_courses_overview(loaded, _today())


@tool("get_course_snapshot")
def course_snapshot_tool(user_course_id: int, config: RunnableConfig) -> dict:
    """Full picture of ONE course in one call: official position (marks earned, minimum needed in the final and which rule decides it, whether passing is still possible, days left), risk level with evidence, attendance, grade trend, the type of work that lost the most marks, missing or upcoming work. For general questions (how am I doing, why at risk). required_in_final is a minimum, not a prediction. Check status and data_gaps."""
    state, error = _course_state(config, user_course_id)
    return error or make_snapshot(state)


@tool("get_course_details")
def course_details_tool(
    user_course_id: int,
    section: Literal["assessments", "attendance", "trend", "missing"],
    config: RunnableConfig,
) -> dict:
    """Detail behind the snapshot, ONLY when the student asks for it. assessments: every graded item with score, percentage, points lost (where exactly marks were lost). attendance: lectures missed with date and topic. trend: grade percentages by date. missing: missing, late and upcoming work."""
    state, error = _course_state(config, user_course_id)
    return error or make_details(state, section)


@tool("simulate_final_score")
def simulate_tool(
    user_course_id: int, hypothetical_final: float, config: RunnableConfig
) -> dict:
    """What-if for the final exam. hypothetical_final is a mark out of the final's maximum, not a percentage: convert first. Applies both rules (total reaches the pass mark AND the final reaches its minimum). outcome: PASS_GUARANTEED, FAIL_GUARANTEED or DEPENDS (on pending work). Never do this arithmetic yourself."""
    state, error = _course_state(config, user_course_id)
    if error:
        return error
    return compact(compute_simulation(state["overview"], hypothetical_final))


@tool("get_study_plan_outline")
def study_plan_tool(user_course_id: int, config: RunnableConfig) -> dict:
    """Ready-made study plan, week by week. plan_text is already written in the student's language: never rewrite it, put the exact token [[PLAN]] in your answer where the plan should appear."""
    state, error = _course_state(config, user_course_id)
    if error:
        return error
    return make_study_plan_text(state, get_language(config))

AGENT_TOOLS = [
    my_courses_overview_tool,
    course_snapshot_tool,
    course_details_tool,
    simulate_tool,
    study_plan_tool,
]