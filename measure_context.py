import json
import time
from datetime import date

from langchain_core.utils.function_calling import convert_to_openai_tool

from student_agent.graph import language_note, load_courses_note
from student_agent.prompts import SYSTEM_PROMPT
from student_agent.tools.agent_tools import AGENT_TOOLS
from student_agent.tools.course_data import build_course_state, load_course_data
from student_agent.tools.views import make_details, make_snapshot, make_study_plan

STUDENT_ID = 2
USER_COURSE_ID = 2
MEASURED_INPUT_TOKENS = 2075   # input tokens of the GPA question in try_agent.py (one call, no tools)


def chars(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return len(text)


print("== Sent with EVERY model call ==")
start = time.perf_counter()
courses_note = load_courses_note(STUDENT_ID)
note_seconds = time.perf_counter() - start

parts = {
    "system prompt": chars(SYSTEM_PROMPT),
    "courses note": chars(courses_note),
    "language note": chars(language_note("How am I doing?")),
}
for tool in AGENT_TOOLS:
    parts[f"tool: {tool.name}"] = chars(convert_to_openai_tool(tool))

total = sum(parts.values())
for label, size in parts.items():
    print(f"{label:<38}{size:>7} chars {size / total:>6.0%}")
print(f"{'TOTAL per model call':<38}{total:>7} chars")
print(f"measured: {MEASURED_INPUT_TOKENS} input tokens for one call, "
      f"so about {total / MEASURED_INPUT_TOKENS:.1f} characters per token")

print("\n== Sent only when a tool is called (student 2) ==")
start = time.perf_counter()
data = load_course_data(STUDENT_ID, USER_COURSE_ID)
load_seconds = time.perf_counter() - start

start = time.perf_counter()
state = build_course_state(data, date.today())
build_seconds = time.perf_counter() - start

print(f"{'get_course_snapshot':<38}{chars(make_snapshot(state)):>7} chars")
for section in ("assessments", "attendance", "trend", "missing"):
    print(f"{'get_course_details: ' + section:<38}{chars(make_details(state, section)):>7} chars")
print(f"{'get_study_plan_outline':<38}{chars(make_study_plan(state)):>7} chars")

print("\n== Time, no model involved ==")
print(f"courses note (database):   {note_seconds:.2f} s")
print(f"load one course (database): {load_seconds:.2f} s")
print(f"calculations on the rows:   {build_seconds:.3f} s")
print("\nA question that uses one tool makes two model calls, so the per-call total is paid twice.")