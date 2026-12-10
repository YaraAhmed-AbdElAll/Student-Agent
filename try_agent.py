import time

from langgraph.checkpoint.memory import InMemorySaver

from student_agent.graph import build_graph, chat_with_stats

# Keeps the free tokens-per-minute limit from stopping the next question.
# Lower it (or set it to 0) after upgrading to a paid tier.
PAUSE_SECONDS = 45

graph = build_graph(checkpointer=InMemorySaver())
STUDENT_ID = 2

questions = [
    "أنا عامل إيه في Data Structures؟",
    "فين ضاعت مني درجات؟",
    "If I get 30 in the final, will I pass?",
    "ممكن خطة مذاكرة؟",
    "What is my GPA?",
    "Which course should I focus on?",
]

totals = {"model_calls": 0, "total_tokens": 0, "seconds": 0.0}
for number, question in enumerate(questions):
    if number:
        time.sleep(PAUSE_SECONDS)

    start = time.perf_counter()
    text, tools_used, stats = chat_with_stats(graph, STUDENT_ID, question)
    seconds = time.perf_counter() - start

    totals["model_calls"] += stats["model_calls"]
    totals["total_tokens"] += stats["total_tokens"]
    totals["seconds"] += seconds

    print("Q:", question)
    print("tools:", tools_used)
    print("cost:", stats)
    print(f"time: {seconds:.1f} s")
    print("A:", text)
    print()

totals["seconds"] = round(totals["seconds"], 1)
print("TOTAL:", totals)