from datetime import date, datetime
import json
import pytest
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from student_agent import graph as graph_module
from student_agent.graph import build_graph, chat, chat_with_stats, is_rate_limit, wait_seconds
from student_agent.tools import agent_tools as at
from student_agent.graph import language_note as real_language_note
from student_agent.graph import load_courses_note as real_load_courses_note

from student_agent.config import COURSES_NOTE_TTL, RATE_LIMIT_DEFAULT_WAIT, RATE_LIMIT_MAX_WAIT
from student_agent.graph import run_turn


TODAY = date(2026, 11, 1)

U1 = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
U2 = {"input_tokens": 150, "output_tokens": 20, "total_tokens": 170}


class FakeLLM:
    """Plays the model: returns prepared replies and records what it was shown."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []
        self.tools = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages):
     self.seen.append(list(messages))
     reply = self.replies.pop(0)
     if isinstance(reply, Exception):
        raise reply
     return reply


def ai(content="", tool_calls=None, usage=None):
    kwargs = {}
    if tool_calls:
        kwargs["tool_calls"] = tool_calls
    if usage:
        kwargs["usage_metadata"] = usage
    return AIMessage(content=content, **kwargs)


def ask_tool(name, usage=None, **args):
    return ai(tool_calls=[{"name": name, "args": args, "id": "call_1"}], usage=usage)


def say(text, usage=None):
    return ai(content=text, usage=usage)

def garbage():
    return say("Sorry\n\n...\n\n…\n\n...\n\nWe need to answer: Provide concise answer")

class RateLimited(Exception):
    status_code = 429


def limited():
    return RateLimited("Rate limit reached for model. Please try again in 2.5s.")


def main_data():
    return {
        "name": "Data Structures",
        "enrollment_date": date(2026, 9, 1),
        "course_row": (50, 50, date(2026, 12, 2), 6, None, 15, 35),
        "assessment_rows": [
            ("Quiz 1", "quiz", 5, 10, date(2026, 10, 1), 9, datetime(2026, 10, 1, 9, 0)),
            ("Quiz 2", "quiz", 5, 10, date(2026, 10, 10), 5, datetime(2026, 10, 10, 9, 0)),
            ("Quiz 3", "quiz", 5, 10, date(2026, 10, 20), 4, datetime(2026, 10, 20, 9, 0)),
        ],
        "lecture_rows": [
            (f"Lecture {n}", date(2026, 10, n), f"Topic {n}", True) for n in range(1, 4)
        ],
    }


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(graph_module, "SYSTEM_PROMPT", "")
    monkeypatch.setattr(graph_module, "load_courses_note", lambda student_id: "")
    monkeypatch.setattr(graph_module, "language_note", lambda text: "")
    monkeypatch.setattr(at, "_today", lambda: TODAY)
    monkeypatch.setattr(graph_module, "_note_cache", {})    

def new_graph(llm):
    return build_graph(llm=llm, checkpointer=InMemorySaver())


def test_the_model_is_given_the_five_agent_tools():
    llm = FakeLLM([])
    new_graph(llm)
    assert {t.name for t in llm.tools} == {
        "get_my_courses_overview", "get_course_snapshot", "get_course_details",
        "simulate_final_score", "get_study_plan_outline",
    }


def test_tool_result_goes_back_to_the_model(monkeypatch):
    seen = {}

    def fake_load(student_id, user_course_id):
        seen["pair"] = (student_id, user_course_id)
        return main_data()

    monkeypatch.setattr(at, "load_course_data", fake_load)

    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=5), say("You are fine.")])
    text, tools_used = chat(new_graph(llm), 9, "How am I doing?")

    assert text == "You are fine."
    assert tools_used == ["get_course_snapshot"]
    assert seen["pair"] == (9, 5)  # the student comes from chat(), not from the model
    tool_messages = [m for m in llm.seen[1] if isinstance(m, ToolMessage)]
    assert "Data Structures" in tool_messages[0].content


def test_other_students_course_is_blocked(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: None)

    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=99), say("Not found.")])
    chat(new_graph(llm), 1, "Show me course 99")

    tool_messages = [m for m in llm.seen[1] if isinstance(m, ToolMessage)]
    assert "NOT_YOURS" in tool_messages[0].content


def test_history_is_kept_between_turns():
    llm = FakeLLM([say("first"), say("second")])
    graph = new_graph(llm)
    chat(graph, 1, "Hello")
    chat(graph, 1, "And now?")
    assert [m.content for m in llm.seen[1]] == ["Hello", "first", "And now?"]


def test_students_do_not_share_history():
    llm = FakeLLM([say("a"), say("b")])
    graph = new_graph(llm)
    chat(graph, 1, "I am student one")
    chat(graph, 2, "I am student two")
    assert [m.content for m in llm.seen[1]] == ["I am student two"]


def test_system_prompt_is_added_but_not_stored(monkeypatch):
    monkeypatch.setattr(graph_module, "SYSTEM_PROMPT", "RULES")
    llm = FakeLLM([say("one"), say("two")])
    graph = new_graph(llm)
    chat(graph, 1, "Hi")
    chat(graph, 1, "Again")
    for call in llm.seen:
        assert isinstance(call[0], SystemMessage)
        assert call[0].content == "RULES"
        assert sum(isinstance(m, SystemMessage) for m in call) == 1


def test_tools_used_counts_only_the_current_turn(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())

    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=5), say("ok"), say("sure")])
    graph = new_graph(llm)
    _, first = chat(graph, 1, "Q1")
    _, second = chat(graph, 1, "Q2")

    assert first == ["get_course_snapshot"]
    assert second == []


def test_old_tool_results_are_not_resent(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())

    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=5), say("reply1"), say("reply2")])
    graph = new_graph(llm)
    chat(graph, 9, "Q1")
    chat(graph, 9, "Q2")

    third_call = llm.seen[2]
    assert [m.type for m in third_call] == ["human", "ai", "human"]
    assert [m.content for m in third_call] == ["Q1", "reply1", "Q2"]


def test_only_the_last_turns_are_sent(monkeypatch):
    monkeypatch.setattr(graph_module, "HISTORY_TURNS", 2)
    llm = FakeLLM([say("r1"), say("r2"), say("r3"), say("r4")])
    graph = new_graph(llm)
    for question in ("Q1", "Q2", "Q3", "Q4"):
        chat(graph, 1, question)

    assert [m.content for m in llm.seen[3]] == ["Q2", "r2", "Q3", "r3", "Q4"]


def test_the_full_history_stays_in_the_checkpointer(monkeypatch):
    monkeypatch.setattr(graph_module, "HISTORY_TURNS", 1)
    llm = FakeLLM([say("r1"), say("r2"), say("r3")])
    graph = new_graph(llm)
    for question in ("Q1", "Q2", "Q3"):
        chat(graph, 1, question)

    state = graph.get_state({"configurable": {"thread_id": "student-1"}})
    assert len(state.values["messages"]) == 6          # nothing was deleted
    assert [m.content for m in llm.seen[2]] == ["Q2", "r2", "Q3"]  # the model saw less


def test_stats_are_summed_over_the_turn(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())

    llm = FakeLLM([
        ask_tool("get_course_snapshot", usage=U1, user_course_id=5),
        say("done", usage=U2),
    ])
    text, tools_used, stats = chat_with_stats(new_graph(llm), 9, "Hi")

    assert text == "done"
    assert tools_used == ["get_course_snapshot"]
    assert stats == {
        "model_calls": 2, "input_tokens": 250, "output_tokens": 30,
        "total_tokens": 280, "rate_limited": False,
    }


def test_stats_without_usage_info_are_zero():
    llm = FakeLLM([say("hello")])
    _, _, stats = chat_with_stats(new_graph(llm), 1, "Hi")
    assert stats == {
        "model_calls": 1, "input_tokens": 0, "output_tokens": 0,
        "total_tokens": 0, "rate_limited": False,
    }

def test_language_note():
    arabic = real_language_note("أنا عامل إيه في Data Structures؟")
    assert "Egyptian Arabic" in arabic
    assert "المطلوب منك" in arabic   # neutral wording is offered instead of gendered forms      # neutral wording instead of a gendered verb
    assert "English" in real_language_note("How am I doing?")
    assert real_language_note("30") == ""
    assert real_language_note("") == ""


def test_courses_note_lists_only_current_courses(monkeypatch):
    monkeypatch.setattr(graph_module, "list_student_courses", lambda student_id: {
        "status": "OK",
        "courses": [
            {"user_course_id": 2, "name": "Data Structures", "completed": False},
            {"user_course_id": 7, "name": "Old Course", "completed": True},
            {"user_course_id": 5, "name": "Algorithms", "completed": False},
        ],
    })
    note = real_load_courses_note(9)
    assert "2 = Data Structures" in note
    assert "5 = Algorithms" in note
    assert "Old Course" not in note


def test_courses_note_is_empty_without_current_courses(monkeypatch):
    monkeypatch.setattr(
        graph_module, "list_student_courses",
        lambda student_id: {"status": "NO_COURSES", "courses": []},
    )
    assert real_load_courses_note(9) == ""


def test_courses_note_is_loaded_once_and_sent_with_every_model_call(monkeypatch):
    calls = []

    def fake_note(student_id):
        calls.append(student_id)
        return "COURSES: 2 = Data Structures"

    monkeypatch.setattr(graph_module, "load_courses_note", fake_note)
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())

    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=2), say("ok")])
    chat(new_graph(llm), 9, "How am I doing?")

    assert calls == [9]
    assert len(llm.seen) == 2
    for call in llm.seen:
        assert isinstance(call[0], SystemMessage)
        assert "2 = Data Structures" in call[0].content


def test_language_note_reaches_the_model(monkeypatch):
    monkeypatch.setattr(graph_module, "language_note", real_language_note)
    llm = FakeLLM([say("تمام")])
    chat(new_graph(llm), 1, "ممكن خطة مذاكرة؟")
    assert "Egyptian Arabic" in llm.seen[0][0].content  

    

def test_is_rate_limit():
    assert is_rate_limit(RateLimited("anything")) is True
    assert is_rate_limit(Exception("Error code: 429 - too many requests")) is True
    assert is_rate_limit(Exception("Rate limit reached for model")) is True
    assert is_rate_limit(ValueError("boom")) is False


def test_wait_seconds():
    assert wait_seconds(Exception("Please try again in 2.5s.")) == 3.5
    assert wait_seconds(Exception("Please try again in 250ms.")) == 1.25
    assert wait_seconds(Exception("Please try again in 1m30s.")) == RATE_LIMIT_MAX_WAIT
    assert wait_seconds(Exception("Please try again in 5m")) == RATE_LIMIT_MAX_WAIT
    assert wait_seconds(Exception("slow down")) == RATE_LIMIT_DEFAULT_WAIT
    assert wait_seconds(Exception("Please retry in 2s.")) == 3.0
    assert wait_seconds(Exception("Try again in 3s")) == 4.0


def test_one_rate_limit_is_waited_out(monkeypatch):
    slept = []
    monkeypatch.setattr(graph_module.time, "sleep", slept.append)

    llm = FakeLLM([limited(), say("fine")])
    text, tools_used = chat(new_graph(llm), 1, "Hi")

    assert text == "fine"
    assert slept == [3.5]
    assert len(llm.seen) == 2


def test_two_rate_limits_give_a_friendly_answer_in_the_students_language(monkeypatch):
    monkeypatch.setattr(graph_module.time, "sleep", lambda seconds: None)

    arabic = chat(new_graph(FakeLLM([limited(), limited()])), 1, "أنا عامل إيه؟")[0]
    english = chat(new_graph(FakeLLM([limited(), limited()])), 1, "How am I doing?")[0]

    assert arabic == graph_module.BUSY_AR
    assert english == graph_module.BUSY_EN


def test_other_errors_are_not_hidden(monkeypatch):
    slept = []
    monkeypatch.setattr(graph_module.time, "sleep", slept.append)

    with pytest.raises(ValueError):
        chat(new_graph(FakeLLM([ValueError("boom")])), 1, "Hi")
    assert slept == []


def test_busy_notice_is_not_sent_to_the_model_as_history(monkeypatch):
    monkeypatch.setattr(graph_module.time, "sleep", lambda seconds: None)

    llm = FakeLLM([limited(), limited(), say("ok")])
    graph = new_graph(llm)
    chat(graph, 1, "Q1")
    chat(graph, 1, "Q2")

    assert [m.content for m in llm.seen[2]] == ["Q1", "Q2"]


def test_stats_flag_a_rate_limited_turn(monkeypatch):
    monkeypatch.setattr(graph_module.time, "sleep", lambda seconds: None)

    llm = FakeLLM([limited(), limited()])
    text, tools_used, stats = chat_with_stats(new_graph(llm), 1, "Hi")

    assert text == graph_module.BUSY_EN
    assert tools_used == []
    assert stats["rate_limited"] is True  


def test_courses_note_is_kept_for_a_while(monkeypatch):
    calls = []

    def fake_list(student_id):
        calls.append(student_id)
        return {"status": "OK", "courses": [
            {"user_course_id": 2, "name": "Data Structures", "completed": False}]}

    monkeypatch.setattr(graph_module, "list_student_courses", fake_list)
    clock = {"now": 100.0}
    monkeypatch.setattr(graph_module, "_now", lambda: clock["now"])

    first = real_load_courses_note(9)
    clock["now"] += 60
    second = real_load_courses_note(9)
    assert first == second
    assert calls == [9]

    clock["now"] += COURSES_NOTE_TTL + 1
    real_load_courses_note(9)
    assert calls == [9, 9]


def test_the_courses_note_cache_is_per_student(monkeypatch):
    calls = []

    def fake_list(student_id):
        calls.append(student_id)
        return {"status": "NO_COURSES", "courses": []}

    monkeypatch.setattr(graph_module, "list_student_courses", fake_list)
    real_load_courses_note(9)
    real_load_courses_note(10)
    real_load_courses_note(9)
    assert calls == [9, 10]


def test_a_database_error_is_not_cached(monkeypatch):
    attempts = []

    def flaky(student_id):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("database down")
        return {"status": "NO_COURSES", "courses": []}

    monkeypatch.setattr(graph_module, "list_student_courses", flaky)
    with pytest.raises(RuntimeError):
        real_load_courses_note(9)
    assert real_load_courses_note(9) == ""
    assert len(attempts) == 2


def test_run_turn_returns_the_tool_results(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([ask_tool("get_course_snapshot", user_course_id=5), say("done")])

    turn = run_turn(new_graph(llm), 9, "How am I doing?")

    assert turn["reply"] == "done"
    assert turn["tools"] == ["get_course_snapshot"]
    assert len(turn["tool_results"]) == 1
    assert "Data Structures" in turn["tool_results"][0]
    assert turn["stats"]["model_calls"] == 2


def test_the_plan_is_written_in_the_language_of_the_question(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([
        ask_tool("get_study_plan_outline", user_course_id=5), say("تمام"),
        ask_tool("get_study_plan_outline", user_course_id=5), say("ok"),
    ])
    graph = new_graph(llm)
    chat(graph, 1, "ممكن خطة مذاكرة؟")
    chat(graph, 1, "Make me a study plan.")

    arabic = [m for m in llm.seen[1] if isinstance(m, ToolMessage)][0].content
    english = [m for m in llm.seen[3] if isinstance(m, ToolMessage)][0].content
    assert json.loads(arabic)["plan_text"].startswith("الأسبوع 1: ")
    assert json.loads(english)["plan_text"].startswith("Week 1: ")   


def test_garbled_answer_is_retried_once():
    llm = FakeLLM([garbage(), say("Clean answer.")])
    text, _ = chat(new_graph(llm), 1, "Hi")
    assert text == "Clean answer."
    assert len(llm.seen) == 2
    assert "garbled" in llm.seen[1][0].content    # the retry carries a hint


def test_two_garbled_answers_give_a_notice_in_the_students_language():
    arabic = chat(new_graph(FakeLLM([garbage(), garbage()])), 1, "أنا عامل إيه؟")[0]
    english = chat(new_graph(FakeLLM([garbage(), garbage()])), 1, "How am I?")[0]
    assert arabic == graph_module.GARBLED_AR
    assert english == graph_module.GARBLED_EN


def test_the_garbled_notice_is_not_sent_back_as_history():
    llm = FakeLLM([garbage(), garbage(), say("ok")])
    graph = new_graph(llm)
    chat(graph, 1, "Q1")
    chat(graph, 1, "Q2")
    assert [m.content for m in llm.seen[2]] == ["Q1", "Q2"]


def test_the_plan_is_put_in_place_by_the_app(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([
        ask_tool("get_study_plan_outline", user_course_id=5),
        say("Here is your plan:\n[[PLAN]]\nWant changes?"),
    ])
    text, tools = chat(new_graph(llm), 1, "Make me a study plan.")
    tool_message = [m for m in llm.seen[1] if isinstance(m, ToolMessage)][0]
    plan = json.loads(tool_message.content)["plan_text"]
    assert tools == ["get_study_plan_outline"]
    assert text == f"Here is your plan:\n{plan}\nWant changes?"


def test_the_plan_comes_out_in_arabic_for_an_arabic_question(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([
        ask_tool("get_study_plan_outline", user_course_id=5),
        say("تمام:\n[[PLAN]]\nنعدّل؟"),
    ])
    text, _ = chat(new_graph(llm), 1, "ممكن خطة مذاكرة؟")
    assert "الأسبوع 1:" in text


def test_a_forgotten_placeholder_still_gets_the_plan(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([ask_tool("get_study_plan_outline", user_course_id=5), say("Here you go.")])
    text, _ = chat(new_graph(llm), 1, "Make me a study plan.")
    assert text.startswith("Here you go.\n\nWeek 1:")


def test_a_placeholder_without_a_plan_is_removed():
    llm = FakeLLM([say("Sure.\n[[PLAN]]\nBye")])
    text, _ = chat(new_graph(llm), 1, "Hi")
    assert "[[PLAN]]" not in text


def test_the_finished_plan_is_what_the_next_question_sees(monkeypatch):
    monkeypatch.setattr(at, "load_course_data", lambda student_id, user_course_id: main_data())
    llm = FakeLLM([
        ask_tool("get_study_plan_outline", user_course_id=5),
        say("Plan:\n[[PLAN]]"),
        say("fine"),
    ])
    graph = new_graph(llm)
    chat(graph, 1, "Plan please")
    chat(graph, 1, "Thanks")
    previous = [m for m in llm.seen[2] if m.type == "ai"]
    assert "Week 1:" in previous[0].content
    assert "[[PLAN]]" not in previous[0].content         