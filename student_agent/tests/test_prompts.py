import inspect

from student_agent import graph as graph_module
from student_agent.prompts import SYSTEM_PROMPT
from student_agent.tools import agent_tools, final_simulation, risk_assessment, views

# Every field the prompt talks about must really exist in the code that returns it.
# If someone renames a field, this test fails and reminds us to update the prompt.
FIELDS = {
    "required_in_final": views,
    "binding_rule": views,
    "pass_still_possible": views,
    "coursework_max": views,
    "course_total_ok": views,
    "course_total": views,
    "escalated_by_time": views,
    "midterm_scenarios": views,
    "data_gaps": views,
    "points_lost": views,
    "change_pct_points": views,
    "biggest_drop": views,
    "outcome": final_simulation,
    "needed_from_pending": final_simulation,
    "failed_rule": final_simulation,
    "points_short": final_simulation,
    "final_points_short": final_simulation,
    "total_if_pending_zero": final_simulation,
    "total_if_pending_full": final_simulation,
}

GAP_CODES = [
    "MIDTERM_NOT_RECORDED",
    "FINAL_RESULT_NOT_RECORDED",
    "NOT_ENOUGH_GRADES_FOR_TREND",
    "NO_ATTENDANCE_DATA",
    "COURSE_TOTAL_MISMATCH",
]


def test_graph_uses_the_real_prompt_by_default():
    assert graph_module.SYSTEM_PROMPT == SYSTEM_PROMPT
    assert len(SYSTEM_PROMPT) > 500


def test_prompt_is_not_bloated():
    # It is sent with every model call, so it must stay small.
    assert len(SYSTEM_PROMPT) < 5800


def test_prompt_only_names_fields_that_exist():
    for field, module in FIELDS.items():
        assert field in SYSTEM_PROMPT, field
        assert f'"{field}"' in inspect.getsource(module), field


def test_prompt_names_the_real_tools():
    names = {t.name for t in agent_tools.AGENT_TOOLS}
    assert len(names) == 5
    for name in names:
        assert name in SYSTEM_PROMPT, name


def test_prompt_covers_every_data_gap():
    source = inspect.getsource(risk_assessment)
    for code in GAP_CODES:
        assert code in source, code
        assert code in SYSTEM_PROMPT, code


def test_prompt_keeps_its_main_rules():
    for phrase in (
        "LATEST message", "[[PLAN]]", "every time", "never a portal or an office", "lowercase word", "2 to 4 sentences", "PASS_GUARANTEED",
        "never assume gender", "listed at the end of these instructions",
        "even when they pass", "only when it decides",
        "Never present one as the other", "cannot be won back",
        "never for a total", "never say you looked something up",
        
    ):
        assert phrase in SYSTEM_PROMPT, phrase