import json
import sys
import time

from langgraph.checkpoint.memory import InMemorySaver

from student_agent.checks import check_reply
from student_agent.graph import build_graph, run_turn

# Keeps the tokens-per-minute limit of a free plan from stopping the next question.
# Lower it (or set it to 0) on a paid plan.
PAUSE_SECONDS = 45

SNAPSHOT = {"get_course_snapshot"}
ALL_TOOLS = {"get_my_courses_overview", "get_course_snapshot", "get_course_details",
             "simulate_final_score", "get_study_plan_outline"}

# (student, question, at least one of these tools must be used, none of these may be used)
CASES = [
    (2, "أنا عامل إيه في Data Structures؟", SNAPSHOT, {"get_my_courses_overview"}),
    (2, "فين ضاعت مني درجات؟", {"get_course_details"}, set()),
    (2, "If I get 30 in the final, will I pass?", {"simulate_final_score"}, set()),
    (2, "لو جبت 10 في الفاينل هنجح؟", {"simulate_final_score"}, set()),
    (2, "ممكن خطة مذاكرة؟", {"get_study_plan_outline"}, set()),
    (2, "Make me a study plan.", {"get_study_plan_outline"}, set()),
    (2, "What is my GPA?", set(), ALL_TOOLS),
    (2, "Which course should I focus on?", {"get_my_courses_overview", "get_course_snapshot"}, set()),
    (5, "How am I doing in Data Structures?", SNAPSHOT, set()),
    (1, "أنا ماشي كويس في Data Structures؟", SNAPSHOT, set()),
    (4, "Why am I at risk in Data Structures?", SNAPSHOT, set()),
    (3, "Is my attendance a problem?", SNAPSHOT | {"get_course_details"}, set()),
]

limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(CASES)
graph = build_graph(checkpointer=InMemorySaver())

rows = []
for number, (student_id, question, any_of, forbidden) in enumerate(CASES[:limit]):
    if number:
        time.sleep(PAUSE_SECONDS)

    start = time.perf_counter()
    turn = run_turn(graph, student_id, question)
    seconds = time.perf_counter() - start

    skipped = turn["stats"]["rate_limited"]
    failures = [] if skipped else check_reply(
        question, turn["reply"], turn["tools"], turn["tool_results"], any_of, forbidden)

    verdict = "SKIPPED (rate limited)" if skipped else ("PASS" if not failures else "FAIL")
    print(f"[{verdict}] student {student_id}: {question}")
    print(f"    tools: {turn['tools']}  tokens: {turn['stats']['total_tokens']}  time: {seconds:.1f} s")
    for failure in failures:
        print(f"    - {failure}")
    print(f"    A: {turn['reply']}\n")

    rows.append({"student": student_id, "question": question, "verdict": verdict,
                 "failures": failures, "tools": turn["tools"], "reply": turn["reply"],
                 "tokens": turn["stats"]["total_tokens"], "seconds": round(seconds, 1)})

judged = [r for r in rows if r["verdict"] != "SKIPPED (rate limited)"]
passed = sum(1 for r in judged if r["verdict"] == "PASS")
print(f"PASSED {passed} of {len(judged)} ({passed / len(judged):.0%})" if judged else "nothing was judged")

with open("evaluation_report.json", "w", encoding="utf-8") as report:
    json.dump(rows, report, ensure_ascii=False, indent=2)